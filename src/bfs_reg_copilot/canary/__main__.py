"""Run the canary: `python -m bfs_reg_copilot.canary`. Settings come from environment variables.

BFS_CANARY_URL           the service, for example http://bfs-bfs-reg-copilot:80
BFS_CANARY_API_KEY       the service's access key (from the Secret; never logged)
BFS_CANARY_ITEMS         path to the items file
BFS_CANARY_INTERVAL_S    seconds between passes (default 21600 = 6 hours, minimum 600)
BFS_CANARY_PACE_S        seconds between questions (default 35; the service allows 2 a minute)
BFS_CANARY_FIRST_DELAY_S seconds to wait before the first pass (default 60)
BFS_CANARY_TIMEOUT_S     seconds to wait for one answer (default 120)
BFS_CANARY_METRICS_PORT  where the metrics are served (default 9100)
"""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import httpx

from bfs_reg_copilot.canary.exporter import CanaryMetrics, make_server
from bfs_reg_copilot.canary.items import CanaryConfigError, CanaryItem, load_items
from bfs_reg_copilot.canary.runner import run_once

log = logging.getLogger("bfs_reg_copilot.canary")
MIN_INTERVAL_S = 600.0
EXIT_OK = 0
EXIT_CONFIG = 2


@dataclass(frozen=True)
class Config:
    url: str
    key: str
    items_path: Path
    interval_s: float
    pace_s: float
    first_delay_s: float
    timeout_s: float
    port: int


def _number(env: Mapping[str, str], name: str, default: float, minimum: float) -> float:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise CanaryConfigError(f"{name} must be a number") from exc
    if value < minimum:
        raise CanaryConfigError(f"{name} must be at least {minimum:g}")
    return value


def config_from_env(env: Mapping[str, str]) -> Config:
    url = env.get("BFS_CANARY_URL", "").rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise CanaryConfigError("BFS_CANARY_URL must start with http:// or https://")
    key = env.get("BFS_CANARY_API_KEY", "")
    if not key:
        raise CanaryConfigError("BFS_CANARY_API_KEY is required")
    items = env.get("BFS_CANARY_ITEMS", "")
    if not items:
        raise CanaryConfigError("BFS_CANARY_ITEMS is required")
    return Config(
        url=url,
        key=key,
        items_path=Path(items),
        interval_s=_number(env, "BFS_CANARY_INTERVAL_S", 21600.0, MIN_INTERVAL_S),
        pace_s=_number(env, "BFS_CANARY_PACE_S", 35.0, 1.0),
        first_delay_s=_number(env, "BFS_CANARY_FIRST_DELAY_S", 60.0, 0.0),
        timeout_s=_number(env, "BFS_CANARY_TIMEOUT_S", 120.0, 5.0),
        port=int(_number(env, "BFS_CANARY_METRICS_PORT", 9100.0, 1.0)),
    )


def run_loop(
    config: Config,
    items: tuple[CanaryItem, ...],
    client: httpx.Client,
    metrics: CanaryMetrics,
    stop: threading.Event,
    sleep: Callable[[float], None] | None = None,
) -> None:
    """Pass after pass until told to stop. `sleep` can be replaced in tests."""

    def interruptible(seconds: float) -> None:
        stop.wait(seconds)  # returns early if told to stop

    wait = sleep if sleep is not None else interruptible
    wait(config.first_delay_s)
    while not stop.is_set():
        started = time.monotonic()
        results = run_once(client, config.url, config.key, items, config.pace_s, wait)
        metrics.record_run(results, time.monotonic() - started)
        passed = sum(r.result == "pass" for r in results)
        log.info("canary pass finished: %d of %d passed", passed, len(results))
        if stop.wait(config.interval_s):
            return


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        config = config_from_env(os.environ)
        items = load_items(config.items_path)
    except CanaryConfigError as exc:
        print(f"canary: {exc}", file=sys.stderr)
        return EXIT_CONFIG
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    metrics = CanaryMetrics()
    # Only Prometheus can reach this pod (a network rule says so), so it listens on all addresses.
    server = make_server(metrics, "0.0.0.0", config.port)  # noqa: S104
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("canary started: %d questions, one pass every %.0f s", len(items), config.interval_s)
    client = httpx.Client(timeout=httpx.Timeout(config.timeout_s), follow_redirects=False)
    try:
        run_loop(config, items, client, metrics, stop)
    finally:
        client.close()
        server.shutdown()
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
