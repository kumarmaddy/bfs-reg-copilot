"""In-process metrics in the Prometheus text format.

No dependency: a few counters and one histogram, behind a lock. They reset when the process
restarts, which Prometheus handles. Nothing here ever holds question text or answer text: only
counts, durations and fixed labels.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any, Final

BUCKETS: Final = (0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0)
RECENT: Final = 200  # how many recent durations back the percentiles on the status page
OUTCOMES: Final = (
    "answered",
    "refused",
    "uncited",
    "busy",
    "dependency_unavailable",
    "unusable_output",
    "internal",
)
DEPENDENCIES: Final = ("database", "embedding_model", "generator", "unknown")
CONTENT_TYPE: Final = "text/plain; version=0.0.4; charset=utf-8"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def percentile(values: list[float], fraction: float) -> float | None:
    """Nearest-rank percentile; None when there is nothing to measure."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(fraction * len(ordered)))
    return ordered[rank - 1]


def _rate(tokens: int | float, seconds: float) -> float | None:
    """Tokens per second, or None when nothing has been timed yet."""
    return round(tokens / seconds, 2) if seconds > 0 else None


class Metrics:
    def __init__(
        self, info: Mapping[str, str] | None = None, clock: Callable[[], float] = time.time
    ) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._info = dict(info or {})
        self.started_at = clock()
        self._outcomes = dict.fromkeys(OUTCOMES, 0)
        self._bucket_counts = [0] * len(BUCKETS)  # per bucket, not cumulative
        self._count = 0
        self._sum = 0.0
        self._recent: deque[float] = deque(maxlen=RECENT)
        self._citations = 0
        self._unverified = 0
        self._ready = {"ok": 0, "failed": 0}
        self._auth_failures = 0
        self._rate_limited = 0
        self._dependency_failures = dict.fromkeys(DEPENDENCIES, 0)
        self._last_ready: bool | None = None
        self._in_progress = 0
        self._model_calls = 0
        self._model_tokens = {"prompt": 0, "completion": 0}
        self._model_bucket_counts = [0] * len(BUCKETS)
        self._model_count = 0
        self._model_sum = 0.0
        self._phase = {
            "prefill_tokens": 0,
            "prefill_seconds": 0.0,
            "decode_tokens": 0,
            "decode_seconds": 0.0,
        }

    def record_model_timing(
        self, prefill_tokens: int, prefill_seconds: float, decode_tokens: int, decode_seconds: float
    ) -> None:
        """Reading the prompt and writing the reply, for the calls where the provider said."""
        with self._lock:
            self._phase["prefill_tokens"] += max(0, prefill_tokens)
            self._phase["prefill_seconds"] += max(0.0, prefill_seconds)
            self._phase["decode_tokens"] += max(0, decode_tokens)
            self._phase["decode_seconds"] += max(0.0, decode_seconds)

    def ask_started(self) -> None:
        with self._lock:
            self._in_progress += 1

    def ask_finished(self) -> None:
        with self._lock:
            self._in_progress = max(0, self._in_progress - 1)

    def record_dependency_failure(self, dependency: str) -> None:
        label = dependency if dependency in self._dependency_failures else "unknown"
        with self._lock:
            self._dependency_failures[label] += 1

    def record_model_usage(
        self, prompt_tokens: int, completion_tokens: int, seconds: float
    ) -> None:
        """What one question cost the model: tokens in and out, and the time the model took."""
        with self._lock:
            self._model_calls += 1
            self._model_tokens["prompt"] += max(0, prompt_tokens)
            self._model_tokens["completion"] += max(0, completion_tokens)
            self._model_count += 1
            self._model_sum += seconds
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    self._model_bucket_counts[i] += 1
                    break

    def record_ask(
        self, outcome: str, seconds: float, citations: int = 0, unverified: int = 0
    ) -> None:
        label = outcome if outcome in self._outcomes else "internal"
        with self._lock:
            self._outcomes[label] += 1
            self._count += 1
            self._sum += seconds
            self._recent.append(seconds)
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    self._bucket_counts[i] += 1
                    break
            self._citations += citations
            self._unverified += unverified

    def record_ready(self, ok: bool) -> None:
        with self._lock:
            self._ready["ok" if ok else "failed"] += 1
            self._last_ready = ok

    def record_auth_failure(self) -> None:
        with self._lock:
            self._auth_failures += 1

    def record_rate_limited(self) -> None:
        with self._lock:
            self._rate_limited += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            recent = list(self._recent)
            return {
                "uptime_s": self._clock() - self.started_at,
                "requests": dict(self._outcomes),
                "latency": {
                    "count": len(recent),
                    "p50": percentile(recent, 0.50),
                    "p95": percentile(recent, 0.95),
                },
                "in_progress": self._in_progress,
                "model": {
                    "calls": self._model_calls,
                    "prompt_tokens": self._model_tokens["prompt"],
                    "completion_tokens": self._model_tokens["completion"],
                    "seconds": round(self._model_sum, 3),
                    "prefill_tokens_per_s": _rate(
                        self._phase["prefill_tokens"], self._phase["prefill_seconds"]
                    ),
                    "decode_tokens_per_s": _rate(
                        self._phase["decode_tokens"], self._phase["decode_seconds"]
                    ),
                },
                "dependency_failures": dict(self._dependency_failures),
            }

    def render(self) -> str:
        with self._lock:
            lines: list[str] = []

            def add(name: str, kind: str, help_text: str) -> None:
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} {kind}")

            add("bfs_ask_requests_total", "counter", "Questions handled, by outcome.")
            for outcome, n in self._outcomes.items():
                lines.append(f'bfs_ask_requests_total{{outcome="{outcome}"}} {n}')
            add("bfs_ask_duration_seconds", "histogram", "Time to handle a question.")
            running = 0
            for bound, n in zip(BUCKETS, self._bucket_counts, strict=True):
                running += n
                lines.append(f'bfs_ask_duration_seconds_bucket{{le="{bound:g}"}} {running}')
            lines.append(f'bfs_ask_duration_seconds_bucket{{le="+Inf"}} {self._count}')
            lines.append(f"bfs_ask_duration_seconds_sum {self._sum:.6f}")
            lines.append(f"bfs_ask_duration_seconds_count {self._count}")
            add("bfs_ask_citations_total", "counter", "Citations returned with answers.")
            lines.append(f"bfs_ask_citations_total {self._citations}")
            add(
                "bfs_ask_unverified_citations_total",
                "counter",
                "Citations the model gave that matched no retrieved passage.",
            )
            lines.append(f"bfs_ask_unverified_citations_total {self._unverified}")
            add("bfs_ready_checks_total", "counter", "Readiness checks, by result.")
            for result, n in self._ready.items():
                lines.append(f'bfs_ready_checks_total{{result="{result}"}} {n}')
            add(
                "bfs_auth_failures_total", "counter", "Requests refused for a missing or wrong key."
            )
            lines.append(f"bfs_auth_failures_total {self._auth_failures}")
            add("bfs_rate_limited_total", "counter", "Questions refused by the rate limit.")
            lines.append(f"bfs_rate_limited_total {self._rate_limited}")
            add(
                "bfs_dependency_failures_total",
                "counter",
                "Failures of something we depend on, by which one.",
            )
            for dependency, n in self._dependency_failures.items():
                lines.append(f'bfs_dependency_failures_total{{dependency="{dependency}"}} {n}')
            if self._last_ready is not None:
                add("bfs_last_ready_ok", "gauge", "1 if the latest readiness check passed, else 0.")
                lines.append(f"bfs_last_ready_ok {int(self._last_ready)}")
            add(
                "bfs_asks_in_progress",
                "gauge",
                "Questions accepted and not yet finished, including any waiting their turn.",
            )
            lines.append(f"bfs_asks_in_progress {self._in_progress}")
            add("bfs_model_calls_total", "counter", "Questions that called the model.")
            lines.append(f"bfs_model_calls_total {self._model_calls}")
            add("bfs_model_tokens_total", "counter", "Tokens used by the model, by direction.")
            for kind, n in self._model_tokens.items():
                lines.append(f'bfs_model_tokens_total{{kind="{kind}"}} {n}')
            add(
                "bfs_model_duration_seconds",
                "histogram",
                "Time the model took per question. The rest of a question's time is retrieval.",
            )
            model_running = 0
            for bound, n in zip(BUCKETS, self._model_bucket_counts, strict=True):
                model_running += n
                lines.append(f'bfs_model_duration_seconds_bucket{{le="{bound:g}"}} {model_running}')
            lines.append(f'bfs_model_duration_seconds_bucket{{le="+Inf"}} {self._model_count}')
            lines.append(f"bfs_model_duration_seconds_sum {self._model_sum:.6f}")
            lines.append(f"bfs_model_duration_seconds_count {self._model_count}")
            for name, key, kind_help in (
                (
                    "bfs_model_prefill_tokens_total",
                    "prefill_tokens",
                    "Prompt tokens of the calls whose reading time was reported.",
                ),
                (
                    "bfs_model_prefill_seconds_total",
                    "prefill_seconds",
                    "Seconds the model spent reading prompts, for those calls.",
                ),
                (
                    "bfs_model_decode_tokens_total",
                    "decode_tokens",
                    "Reply tokens of the calls whose writing time was reported.",
                ),
                (
                    "bfs_model_decode_seconds_total",
                    "decode_seconds",
                    "Seconds the model spent writing replies, for those calls.",
                ),
            ):
                add(name, "counter", kind_help)
                value = self._phase[key]
                lines.append(
                    f"{name} {value:.6f}" if key.endswith("seconds") else f"{name} {value}"
                )
            add("bfs_info", "gauge", "What is running. The value is always 1.")
            labels = ",".join(f'{k}="{_escape(v)}"' for k, v in sorted(self._info.items()))
            lines.append(f"bfs_info{{{labels}}} 1")
            add("bfs_process_start_time_seconds", "gauge", "Process start, Unix time.")
            lines.append(f"bfs_process_start_time_seconds {self.started_at:.0f}")
            return "\n".join(lines) + "\n"
