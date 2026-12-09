"""What the service reports about itself: failed dependency, cost of a question, how busy it is.

All with fake pipelines: no database, no model, no network. Nothing here may hold question or answer
text, and a dependency is named by a fixed label, never by an error message.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from bfs_reg_copilot.api.app import create_app
from bfs_reg_copilot.api.backend import DEPENDENCY_NAMES
from bfs_reg_copilot.api.metrics import DEPENDENCIES, Metrics
from bfs_reg_copilot.api.schemas import Citation
from bfs_reg_copilot.api.service import AnswerService, Backend
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.types import GatewayError, Usage
from bfs_reg_copilot.rag.output import MALFORMED

CHUNK = "A-OSFI-E23:aaaaaaaaaaaa:s001:c001"
ASK = {"question": "What does E-23 say about inventories? (Acme account 12345)"}


class FakeDatabaseError(Exception):
    pass


class FakeEmbedError(Exception):
    pass


NAMES: dict[type[Exception], str] = {
    GatewayError: "generator",
    FakeEmbedError: "embedding_model",
    FakeDatabaseError: "database",
}
ERRORS = tuple(NAMES)


class Provenance:
    def lookup(self, chunk_ids: Sequence[str]) -> dict[str, Citation]:
        return {
            c: Citation(
                chunk_id=c,
                source_id="A-OSFI-E23",
                section_path=["E-23"],
                page_title="Guideline E-23",
                url="https://example.test/e23",
                retrieved_at=datetime(2026, 11, 1, tzinfo=UTC),
                date_modified=None,
                raw_sha256="a" * 64,
            )
            for c in chunk_ids
        }


class Pipeline:
    """Keeps running totals like the real one, and fails on demand."""

    def __init__(self) -> None:
        self.usage = Usage()
        self.fail: Exception | None = None
        self.text = "An answer."
        self.refuse = False
        self.ready_error: Exception | None = None

    def answer(self, question: str) -> PipelineAnswer:
        self.usage.calls += 1
        self.usage.prompt_tokens += 700
        self.usage.completion_tokens += 40
        self.usage.seconds += 1.5
        if self.fail is not None:
            raise self.fail
        cited = () if self.refuse else (CHUNK,)
        return PipelineAnswer(
            text=self.text, refused=self.refuse, cited_chunks=cited, retrieved_chunks=(CHUNK,)
        )

    def check_ready(self) -> None:
        if self.ready_error is not None:
            raise self.ready_error


def _app(pipeline: Pipeline | None = None) -> tuple[TestClient, Pipeline, Metrics]:
    shared = pipeline or Pipeline()

    def factory() -> Backend:
        return Backend(shared, Provenance(), lambda: None, "663:abc")

    service = AnswerService(
        factory, ERRORS, lock_timeout_s=5.0, ready_wait_s=0.05, dependency_names=NAMES
    )
    metrics = Metrics({"release": "test"})
    app = create_app(service, {"release": "test"}, metrics=metrics)
    return TestClient(app, raise_server_exceptions=False), shared, metrics


# --------------------------------------------------------------------------- which dependency


def test_a_failed_dependency_is_named_in_the_log_the_metrics_and_nowhere_else(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    client, pipeline, _ = _app()
    pipeline.fail = FakeDatabaseError(
        "connection to db.internal.example:5432 refused, password=hunter2"
    )
    response = client.post("/ask", json=ASK)
    assert response.status_code == 503
    assert "hunter2" not in response.text
    assert response.json()["detail"] == "A dependency is unavailable."
    logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "dependency=database" in logs
    assert "FakeDatabaseError" in logs
    assert "hunter2" not in logs
    assert "db.internal" not in logs
    assert 'bfs_dependency_failures_total{dependency="database"} 1' in client.get("/metrics").text


@pytest.mark.parametrize(
    ("error", "name"),
    [
        (GatewayError("model down"), "generator"),
        (FakeEmbedError("embedder down"), "embedding_model"),
        (FakeDatabaseError("db down"), "database"),
    ],
)
def test_every_dependency_has_its_own_label_on_ask_and_on_ready(
    error: Exception, name: str
) -> None:
    client, pipeline, _ = _app()
    pipeline.fail = error
    assert client.post("/ask", json=ASK).status_code == 503
    pipeline.fail = None
    pipeline.ready_error = error
    assert client.get("/ready").status_code == 503
    text = client.get("/metrics").text
    assert f'bfs_dependency_failures_total{{dependency="{name}"}} 2' in text
    assert "bfs_last_ready_ok 0" in text


def test_readiness_recovers_and_the_gauge_follows() -> None:
    client, pipeline, _ = _app()
    pipeline.ready_error = FakeDatabaseError("down")
    client.get("/ready")
    pipeline.ready_error = None
    assert client.get("/ready").status_code == 200
    assert "bfs_last_ready_ok 1" in client.get("/metrics").text


def test_an_error_nobody_named_is_counted_as_unknown() -> None:
    metrics = Metrics()
    metrics.record_dependency_failure("something-new")
    assert 'bfs_dependency_failures_total{dependency="unknown"} 1' in metrics.render()


def test_the_real_dependency_names_cover_what_the_service_treats_as_a_dependency() -> None:
    assert set(DEPENDENCY_NAMES.values()) <= set(DEPENDENCIES)
    assert set(DEPENDENCY_NAMES.values()) == {"generator", "embedding_model", "database"}


# --------------------------------------------------------------------------- what a question cost


def test_tokens_and_model_time_are_counted_per_question() -> None:
    client, _, _ = _app()
    for _ in range(2):
        assert client.post("/ask", json=ASK).status_code == 200
    text = client.get("/metrics").text
    assert "bfs_model_calls_total 2" in text
    assert 'bfs_model_tokens_total{kind="prompt"} 1400' in text
    assert 'bfs_model_tokens_total{kind="completion"} 80' in text
    assert "bfs_model_duration_seconds_count 2" in text
    assert "bfs_model_duration_seconds_sum 3.000000" in text
    assert 'bfs_model_duration_seconds_bucket{le="2"} 2' in text
    assert 'bfs_model_duration_seconds_bucket{le="1"} 0' in text


def test_a_refused_question_and_an_unusable_reply_still_cost_tokens() -> None:
    client, pipeline, _ = _app()
    pipeline.refuse = True
    assert client.post("/ask", json=ASK).status_code == 200
    pipeline.refuse = False
    pipeline.text = f"{MALFORMED}: broken"
    assert client.post("/ask", json=ASK).status_code == 502
    assert 'bfs_model_tokens_total{kind="prompt"} 1400' in client.get("/metrics").text


def test_a_question_that_failed_after_calling_the_model_still_counts() -> None:
    client, pipeline, _ = _app()
    pipeline.fail = GatewayError("late failure")
    client.post("/ask", json=ASK)
    assert "bfs_model_calls_total 1" in client.get("/metrics").text


def test_a_pipeline_that_keeps_no_totals_is_fine() -> None:
    class Bare:
        def answer(self, question: str) -> PipelineAnswer:
            return PipelineAnswer(
                text="ok", refused=False, cited_chunks=(CHUNK,), retrieved_chunks=(CHUNK,)
            )

        def check_ready(self) -> None:
            return None

    service = AnswerService(
        lambda: Backend(Bare(), Provenance(), lambda: None), ERRORS, dependency_names=NAMES
    )
    client = TestClient(create_app(service))
    assert client.post("/ask", json=ASK).status_code == 200
    assert "bfs_model_calls_total 0" in client.get("/metrics").text


def test_a_broken_sink_never_breaks_an_answer() -> None:
    def broken(prompt: int, completion: int, seconds: float) -> None:
        raise RuntimeError("sink down")

    service = AnswerService(
        lambda: Backend(Pipeline(), Provenance(), lambda: None), ERRORS, dependency_names=NAMES
    )
    service.usage_sink = broken
    client = TestClient(create_app(service), raise_server_exceptions=False)
    assert client.post("/ask", json=ASK).status_code == 200


def test_the_metrics_hold_no_question_or_answer_text() -> None:
    client, _, _ = _app()
    client.post("/ask", json=ASK)
    text = client.get("/metrics").text + client.get("/status").text
    assert "Acme" not in text
    assert "12345" not in text
    assert "An answer." not in text


# --------------------------------------------------------------------------- how busy


def test_the_in_progress_gauge_rises_while_a_question_runs_and_returns_to_zero() -> None:
    entered = threading.Event()
    release = threading.Event()

    class Slow(Pipeline):
        def answer(self, question: str) -> PipelineAnswer:
            entered.set()
            release.wait(5)
            return super().answer(question)

    client, _, metrics = _app(Slow())
    worker = threading.Thread(target=lambda: client.post("/ask", json=ASK))
    worker.start()
    assert entered.wait(5)
    assert metrics.snapshot()["in_progress"] == 1
    assert "bfs_asks_in_progress 1" in metrics.render()
    release.set()
    worker.join(5)
    assert metrics.snapshot()["in_progress"] == 0


def test_the_in_progress_gauge_returns_to_zero_after_a_failure() -> None:
    client, pipeline, metrics = _app()
    pipeline.fail = FakeDatabaseError("down")
    client.post("/ask", json=ASK)
    assert metrics.snapshot()["in_progress"] == 0


def test_status_shows_the_new_totals_without_changing_the_old_shape() -> None:
    client, _, _ = _app()
    client.post("/ask", json=ASK)
    body = client.get("/status").json()
    assert body["requests"]["answered"] == 1
    assert set(body["latency"]) == {"count", "p50", "p95"}
    # 4-8a2 adds the two speeds; the 4-8a fields must stay exactly as they were.
    assert {k: v for k, v in body["model"].items() if not k.endswith("_per_s")} == {
        "calls": 1,
        "prompt_tokens": 700,
        "completion_tokens": 40,
        "seconds": 1.5,
    }
    assert body["dependency_failures"] == dict.fromkeys(DEPENDENCIES, 0)
    assert body["in_progress"] == 0
