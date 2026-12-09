"""Turns a question into an API result: runs the pipeline, then resolves citations to lineage.

One request at a time. The baseline holds a single database connection and a single local model,
and neither is safe to share between threads, so requests queue on a lock and give up after a
timeout instead of piling up. Throughput is a Phase 4 concern (metric M3).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from bfs_reg_copilot.api.schemas import Citation, Outcome
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.types import Usage
from bfs_reg_copilot.rag.output import MALFORMED, UNKNOWN

log = logging.getLogger("bfs_reg_copilot.api")


class ServiceError(Exception):
    """A failure the API reports with a fixed, safe message. Never carries internals."""

    def __init__(self, kind: str, status: int, detail: str, dependency: str | None = None) -> None:
        super().__init__(detail)
        self.kind = kind
        self.status = status
        self.detail = detail
        self.dependency = dependency  # which dependency failed: a fixed name, never an error text


class AnsweringPipeline(Protocol):
    def answer(self, question: str) -> PipelineAnswer: ...
    def check_ready(self) -> None: ...


class ProvenanceSource(Protocol):
    def lookup(self, chunk_ids: Sequence[str]) -> dict[str, Citation]:
        """Lineage for the ids that exist; ids that do not exist are left out."""
        ...


@dataclass
class Backend:
    """Everything one request needs. Rebuilt after a dependency failure (a dropped connection)."""

    pipeline: AnsweringPipeline
    provenance: ProvenanceSource
    close: Callable[[], None]
    corpus_fingerprint: str | None = None  # 'count:hash' of the loaded corpus
    # Raises a dependency error if the database cannot answer a trivial query. Optional so that
    # a backend without a database (a test double) needs nothing.
    check_database: Callable[[], None] | None = None


@dataclass(frozen=True)
class AskResult:
    outcome: Outcome
    answer: str
    citations: list[Citation]
    unverified: int


# What a caller sees when the model's reply could not be used. The raw reply is never returned.
_UNUSABLE = "The model's reply could not be used. Try again or rephrase the question."


class AnswerService:
    def __init__(
        self,
        factory: Callable[[], Backend],
        dependency_errors: tuple[type[Exception], ...],
        lock_timeout_s: float = 60.0,
        ready_wait_s: float = 2.0,
        dependency_names: Mapping[type[Exception], str] | None = None,
    ) -> None:
        self._factory = factory
        self._dependency_errors = dependency_errors
        self._dependency_names = dict(dependency_names or {})
        # Called with (prompt tokens, completion tokens, model seconds) after every question that
        # called the model, whatever its outcome: a refused or unusable reply still cost tokens.
        self.usage_sink: Callable[[int, int, float], None] | None = None
        # Called with (prefill tokens, prefill seconds, decode tokens, decode seconds) for the
        # calls whose provider reported the split.
        self.timing_sink: Callable[[int, float, int, float], None] | None = None
        self._lock_timeout_s = lock_timeout_s
        self._ready_wait_s = ready_wait_s
        self._lock = threading.Lock()
        self._backend: Backend | None = None

    def _dependency(self, exc: Exception) -> str:
        """The fixed name of the dependency an exception came from, for logs and metrics."""
        for kind, name in self._dependency_names.items():
            if isinstance(exc, kind):
                return name
        return "unknown"

    def _acquire(self) -> None:
        if not self._lock.acquire(timeout=self._lock_timeout_s):
            raise ServiceError("busy", 503, "The service is handling another question. Try again.")

    def _backend_or_build(self) -> Backend:
        if self._backend is None:
            self._backend = self._factory()
        return self._backend

    def _reset(self) -> None:
        backend, self._backend = self._backend, None
        if backend is not None:
            try:
                backend.close()
            except Exception:
                log.warning("closing a failed backend raised", exc_info=True)

    def close(self) -> None:
        with self._lock:
            self._reset()

    @property
    def corpus_fingerprint(self) -> str | None:
        backend = self._backend
        return None if backend is None else backend.corpus_fingerprint

    def ready(self) -> None:
        """Raises ServiceError(503) unless the database and the model are reachable.

        A question in progress holds the only connection, so waiting for it would hang a probe for
        as long as the answer takes. After a short wait the service reports ready: a question being
        answered shows the database and the model are in use and working.
        """
        if not self._lock.acquire(timeout=self._ready_wait_s):
            return
        try:
            backend = self._backend_or_build()
            backend.pipeline.check_ready()
            if backend.check_database is not None:
                backend.check_database()  # an open connection can be dead: ask it something
        except self._dependency_errors as exc:
            self._reset()
            dependency = self._dependency(exc)
            log.warning("not ready: dependency=%s error=%s", dependency, type(exc).__name__)
            raise ServiceError(
                "dependency_unavailable", 503, "A dependency is unavailable.", dependency
            ) from exc
        finally:
            self._lock.release()

    def ask(self, question: str) -> AskResult:
        self._acquire()
        pipeline: AnsweringPipeline | None = None
        before: Usage | None = None
        retried = False
        try:
            while True:
                try:
                    backend = self._backend_or_build()
                    pipeline = backend.pipeline
                    before = _usage_of(pipeline)
                    answer = pipeline.answer(question)
                    return self._to_result(answer, backend.provenance)
                except self._dependency_errors as exc:
                    self._reset()  # the next request starts from a fresh connection
                    dependency = self._dependency(exc)
                    if not retried and self._safe_to_retry(dependency, pipeline, before):
                        retried = True
                        pipeline, before = None, None
                        log.warning(
                            "dependency failed, retrying once on a fresh connection: "
                            "dependency=%s error=%s",
                            dependency,
                            type(exc).__name__,
                        )
                        continue
                    log.warning(
                        "dependency failed: dependency=%s error=%s", dependency, type(exc).__name__
                    )
                    raise ServiceError(
                        "dependency_unavailable", 503, "A dependency is unavailable.", dependency
                    ) from exc
        finally:
            self._report_usage(pipeline, before)
            self._lock.release()

    @staticmethod
    def _safe_to_retry(
        dependency: str, pipeline: AnsweringPipeline | None, before: Usage | None
    ) -> bool:
        """Retry only a database failure that happened before the model was called.

        A connection that went stale (the database restarted) fails the first query after it. A
        second try on a fresh connection is safe because retrieval only reads. If the model had
        already been called, a retry would pay for a second answer, so it is not done. If we cannot
        tell, it is not done.
        """
        if dependency != "database" or pipeline is None or before is None:
            return False
        now = _usage_of(pipeline)
        return now is not None and now.calls == before.calls

    def _report_usage(self, pipeline: AnsweringPipeline | None, before: Usage | None) -> None:
        """Tell the sink what this question cost. Never allowed to break an answer."""
        if self.usage_sink is None or pipeline is None or before is None:
            return
        try:
            after = _usage_of(pipeline)
            if after is not None and after.calls > before.calls:
                self.usage_sink(
                    after.prompt_tokens - before.prompt_tokens,
                    after.completion_tokens - before.completion_tokens,
                    after.seconds - before.seconds,
                )
                if self.timing_sink is not None:
                    self.timing_sink(
                        after.prefill_tokens - before.prefill_tokens,
                        after.prefill_seconds - before.prefill_seconds,
                        after.decode_tokens - before.decode_tokens,
                        after.decode_seconds - before.decode_seconds,
                    )
        except Exception:
            log.warning("recording model usage failed", exc_info=True)

    @staticmethod
    def _to_result(answer: PipelineAnswer, provenance: ProvenanceSource) -> AskResult:
        if answer.text.startswith(MALFORMED):
            raise ServiceError("unusable_output", 502, _UNUSABLE)
        if answer.refused:
            return AskResult("refused", answer.text, [], 0)
        real = [c for c in answer.cited_chunks if not c.startswith(UNKNOWN)]
        found = provenance.lookup(real)
        citations = [found[c] for c in real if c in found]
        unverified = len(answer.cited_chunks) - len(citations)
        outcome: Outcome = "answered" if citations else "uncited"
        return AskResult(outcome, answer.text, citations, unverified)


def _usage_of(pipeline: AnsweringPipeline) -> Usage | None:
    """A copy of the running totals, if this pipeline keeps them (the real ones do)."""
    usage = getattr(pipeline, "usage", None)
    if not isinstance(usage, Usage):
        return None
    return replace(usage)


def timed(fn: Callable[[], AskResult]) -> tuple[AskResult, int]:
    start = time.monotonic()
    result = fn()
    return result, int((time.monotonic() - start) * 1000)
