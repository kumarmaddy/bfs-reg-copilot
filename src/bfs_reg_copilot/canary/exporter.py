"""The canary's own numbers, in the same Prometheus text format the service uses."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Final

from bfs_reg_copilot.canary.runner import ItemResult

CONTENT_TYPE: Final = "text/plain; version=0.0.4; charset=utf-8"
RESULTS: Final = ("pass", "fail", "error")


class CanaryMetrics:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._runs = 0
        self._last_run: float | None = None
        self._last_duration = 0.0
        self._latest: list[ItemResult] = []

    def record_run(self, results: list[ItemResult], duration_s: float) -> None:
        with self._lock:
            self._runs += 1
            self._last_run = self._clock()
            self._last_duration = duration_s
            self._latest = list(results)

    def pass_ratio(self) -> float | None:
        """Passed over (passed + failed), leaving out the known gaps and the errors.

        This is the regression signal. A known gap has its failure on record already, so it
        must neither hide a new failure nor keep the alert on for ever. Errors are not quality
        evidence either."""
        return self._ratio(lambda r: not r.known_gap)

    def pass_ratio_all(self) -> float | None:
        """The same over every question, known gaps included: the honest total."""
        return self._ratio(lambda r: True)

    def _ratio(self, keep: Callable[[ItemResult], bool]) -> float | None:
        with self._lock:
            chosen = [r for r in self._latest if keep(r)]
        passed = sum(r.result == "pass" for r in chosen)
        failed = sum(r.result == "fail" for r in chosen)
        return passed / (passed + failed) if passed + failed else None

    def render(self) -> str:
        with self._lock:
            latest, runs, last_run = list(self._latest), self._runs, self._last_run
            duration = self._last_duration
        lines: list[str] = []

        def add(name: str, kind: str, help_text: str) -> None:
            lines.extend((f"# HELP {name} {help_text}", f"# TYPE {name} {kind}"))

        add("bfs_canary_runs_total", "counter", "Complete passes over the canary questions.")
        lines.append(f"bfs_canary_runs_total {runs}")
        if last_run is not None:
            add("bfs_canary_last_run_timestamp_seconds", "gauge", "When the latest pass finished.")
            lines.append(f"bfs_canary_last_run_timestamp_seconds {last_run:.0f}")
            add("bfs_canary_run_duration_seconds", "gauge", "How long the latest pass took.")
            lines.append(f"bfs_canary_run_duration_seconds {duration:.1f}")
            add("bfs_canary_items", "gauge", "Questions in the latest pass.")
            lines.append(f"bfs_canary_items {len(latest)}")
            add(
                "bfs_canary_errors",
                "gauge",
                "Questions in the latest pass with no usable reply (not counted as quality).",
            )
            lines.append(f"bfs_canary_errors {sum(r.result == 'error' for r in latest)}")
            ratio = self.pass_ratio()
            if ratio is not None:
                add(
                    "bfs_canary_pass_ratio",
                    "gauge",
                    "Share of questions, known gaps left out, that behaved as expected.",
                )
                lines.append(f"bfs_canary_pass_ratio {ratio:.4f}")
            ratio_all = self.pass_ratio_all()
            if ratio_all is not None:
                add(
                    "bfs_canary_pass_ratio_all",
                    "gauge",
                    "The same share over every question, known gaps included.",
                )
                lines.append(f"bfs_canary_pass_ratio_all {ratio_all:.4f}")
            add(
                "bfs_canary_known_gap_items",
                "gauge",
                "Questions in the latest pass whose failure is already on record.",
            )
            lines.append(f"bfs_canary_known_gap_items {sum(r.known_gap for r in latest)}")
            add(
                "bfs_canary_item_result",
                "gauge",
                "1 for the result each question got in the latest pass, 0 for the others.",
            )
            for r in latest:
                for name in RESULTS:
                    value = int(r.result == name)
                    gap = str(r.known_gap).lower()
                    labels = f'id="{r.item_id}",kind="{r.kind}",result="{name}",known_gap="{gap}"'
                    lines.append(f"bfs_canary_item_result{{{labels}}} {value}")
            add(
                "bfs_canary_item_latency_seconds",
                "gauge",
                "Time the service took to reply to each question in the latest pass.",
            )
            for r in latest:
                lines.append(
                    f'bfs_canary_item_latency_seconds{{id="{r.item_id}"}} {r.latency_s:.1f}'
                )
        return "\n".join(lines) + "\n"


def make_server(metrics: CanaryMetrics, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/metrics":
                body, kind, status = metrics.render().encode(), CONTENT_TYPE, 200
            elif self.path == "/healthz":
                body, kind, status = b"ok\n", "text/plain", 200
            else:
                body, kind, status = b"not found\n", "text/plain", 404
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return None  # scrapes every 15 s would drown the log

    return ThreadingHTTPServer((host, port), Handler)
