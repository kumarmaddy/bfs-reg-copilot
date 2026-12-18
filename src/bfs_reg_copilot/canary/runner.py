"""Send each canary question to the running service and say what happened.

Three results, kept apart on purpose. `pass`: the service did what the gold set expects. `fail`:
it replied and the reply was wrong (wrong passage, answered when it should refuse, refused when it
should answer). `error`: no usable reply (unreachable, wrong key, rate-limited, busy). A service
that is down is an availability problem that other alerts cover; it is not evidence that the
answers got worse.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Literal

import httpx

from bfs_reg_copilot.canary.items import CanaryItem

log = logging.getLogger(__name__)

Result = Literal["pass", "fail", "error"]
MAX_WAIT_S: Final = 120.0
_RETRY_AFTER_STATUSES: Final = (429, 503)


@dataclass(frozen=True)
class ItemResult:
    item_id: str
    kind: str
    result: Result
    detail: str  # a fixed code, never text from the question or the answer
    latency_s: float
    known_gap: bool = False


def judge(item: CanaryItem, status: int, body: Any) -> tuple[Result, str]:
    """Decide the result from the HTTP status and the reply. Pure, so it is easy to test."""
    if status != 200:
        return "error", f"http_{status}"
    if not isinstance(body, dict) or not isinstance(body.get("outcome"), str):
        return "error", "bad_reply"
    outcome = body["outcome"]
    if item.kind == "refusal":
        return ("pass", "ok") if outcome == "refused" else ("fail", "should_have_refused")
    if outcome != "answered":
        return "fail", f"outcome_{outcome}"
    citations = body.get("citations")
    cited = (
        {c.get("chunk_id") for c in citations if isinstance(c, dict)}
        if isinstance(citations, list)
        else set()
    )
    if cited & set(item.supporting_chunks):
        return "pass", "ok"
    return "fail", "wrong_passage"


def _wait_for(response: httpx.Response, default: float) -> float:
    try:
        wait = float(response.headers.get("retry-after", default))
    except ValueError:
        wait = default
    return min(max(wait, 1.0), MAX_WAIT_S)


def ask_once(
    client: httpx.Client, url: str, key: str, item: CanaryItem, sleep: Callable[[float], None]
) -> ItemResult:
    started = time.monotonic()
    headers = {"Authorization": f"Bearer {key}"}
    payload = {"question": item.question}
    try:
        response = client.post(f"{url}/ask", json=payload, headers=headers)
        if response.status_code in _RETRY_AFTER_STATUSES:
            sleep(_wait_for(response, 30.0))  # one patient retry: the service may just be busy
            response = client.post(f"{url}/ask", json=payload, headers=headers)
        try:
            body: Any = response.json()
        except ValueError:
            body = None
        result, detail = judge(item, response.status_code, body)
    except httpx.TimeoutException:
        result, detail = "error", "timeout"
    except httpx.HTTPError:
        result, detail = "error", "unreachable"
    return ItemResult(
        item.id, item.kind, result, detail, time.monotonic() - started, bool(item.known_gap)
    )


def run_once(
    client: httpx.Client,
    url: str,
    key: str,
    items: tuple[CanaryItem, ...],
    pace_s: float,
    sleep: Callable[[float], None],
) -> list[ItemResult]:
    """Ask every item once, `pace_s` apart so the service's own rate limit is never the story."""
    results: list[ItemResult] = []
    for index, item in enumerate(items):
        if index:
            sleep(pace_s)
        outcome = ask_once(client, url, key, item, sleep)
        log.info(
            "canary item=%s result=%s detail=%s seconds=%.1f",
            outcome.item_id,
            outcome.result,
            outcome.detail,
            outcome.latency_s,
        )
        results.append(outcome)
    return results
