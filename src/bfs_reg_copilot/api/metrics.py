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
            add("bfs_info", "gauge", "What is running. The value is always 1.")
            labels = ",".join(f'{k}="{_escape(v)}"' for k, v in sorted(self._info.items()))
            lines.append(f"bfs_info{{{labels}}} 1")
            add("bfs_process_start_time_seconds", "gauge", "Process start, Unix time.")
            lines.append(f"bfs_process_start_time_seconds {self.started_at:.0f}")
            return "\n".join(lines) + "\n"
