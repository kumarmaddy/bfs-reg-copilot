"""Rate limit on /ask, tested with a fake clock and a fake pipeline (no database or model)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from bfs_reg_copilot.api.__main__ import EXIT_OK, EXIT_REFUSED, main
from bfs_reg_copilot.api.app import create_app
from bfs_reg_copilot.api.ratelimit import (
    BURST_ENV,
    PER_MINUTE_ENV,
    SWITCH_ENV,
    RateConfigError,
    TokenBuckets,
    limiter_from_env,
)
from bfs_reg_copilot.api.schemas import Citation
from bfs_reg_copilot.api.service import AnswerService, Backend
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.types import GatewayError

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "deploy" / "helm" / "bfs-reg-copilot"
CHUNK = "A-OSFI-E23:aaaaaaaaaaaa:s001:c001"
GOOD_KEY = "kq7-" + "a1b2c3d4e5f6" * 3
ASK = {"question": "What does E-23 say about inventories?"}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --------------------------------------------------------------------------- the buckets


def test_a_client_can_use_its_burst_then_must_wait() -> None:
    clock = FakeClock()
    buckets = TokenBuckets(burst=3, per_minute=6, clock=clock)  # one token every 10 s
    assert [buckets.take("a") for _ in range(3)] == [0, 0, 0]
    assert buckets.take("a") == 10


def test_tokens_come_back_over_time_but_never_beyond_the_burst() -> None:
    clock = FakeClock()
    buckets = TokenBuckets(burst=2, per_minute=6, clock=clock)
    assert buckets.take("a") == 0
    assert buckets.take("a") == 0
    assert buckets.take("a") > 0
    clock.now += 10
    assert buckets.take("a") == 0
    assert buckets.take("a") > 0
    clock.now += 100_000
    assert [buckets.take("a") for _ in range(3)] == [0, 0, 10]


def test_clients_do_not_share_a_bucket() -> None:
    buckets = TokenBuckets(burst=1, per_minute=1, clock=FakeClock())
    assert buckets.take("a") == 0
    assert buckets.take("a") > 0
    assert buckets.take("b") == 0


def test_the_wait_is_whole_seconds_and_at_least_one() -> None:
    clock = FakeClock()
    buckets = TokenBuckets(burst=1, per_minute=120, clock=clock)  # a token every half second
    assert buckets.take("a") == 0
    assert buckets.take("a") == 1


def test_memory_is_bounded_by_forgetting_the_least_recently_seen_client() -> None:
    buckets = TokenBuckets(burst=1, per_minute=1, clock=FakeClock(), max_clients=3)
    for name in ("a", "b", "c", "d"):
        buckets.take(name)
    assert buckets.clients == 3
    assert buckets.take("a") == 0  # forgotten, so it starts with a full bucket again


def test_unusable_settings_are_refused() -> None:
    with pytest.raises(RateConfigError):
        TokenBuckets(burst=0, per_minute=1)
    with pytest.raises(RateConfigError):
        TokenBuckets(burst=1, per_minute=0)


def test_the_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (SWITCH_ENV, BURST_ENV, PER_MINUTE_ENV):
        monkeypatch.delenv(name, raising=False)
    default = limiter_from_env()
    assert default is not None
    assert (default.burst, default.per_minute) == (3, 2.0)
    monkeypatch.setenv(BURST_ENV, "5")
    monkeypatch.setenv(PER_MINUTE_ENV, "12")
    tuned = limiter_from_env()
    assert tuned is not None
    assert (tuned.burst, tuned.per_minute) == (5, 12.0)
    monkeypatch.setenv(SWITCH_ENV, "OFF")
    assert limiter_from_env() is None
    monkeypatch.delenv(SWITCH_ENV)
    monkeypatch.setenv(BURST_ENV, "many")
    with pytest.raises(RateConfigError):
        limiter_from_env()


# --------------------------------------------------------------------------- the HTTP layer


class _Provenance:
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


class _Pipeline:
    def answer(self, question: str) -> PipelineAnswer:
        return PipelineAnswer(
            text="An answer.", refused=False, cited_chunks=(CHUNK,), retrieved_chunks=(CHUNK,)
        )

    def check_ready(self) -> None:
        return None


def _client(
    limiter: TokenBuckets | None, api_key: str | None = None
) -> tuple[TestClient, FakeClock]:
    clock = FakeClock()

    def factory() -> Backend:
        return Backend(_Pipeline(), _Provenance(), lambda: None, "663:abc")

    service = AnswerService(factory, (GatewayError,), lock_timeout_s=5.0, ready_wait_s=0.05)
    app = create_app(service, {"release": "test"}, api_key=api_key, rate_limiter=limiter)
    return TestClient(app, raise_server_exceptions=False), clock


def _limited(burst: int = 2) -> tuple[TestClient, FakeClock]:
    clock = FakeClock()
    client, _ = _client(TokenBuckets(burst=burst, per_minute=6, clock=clock))
    return client, clock


def test_without_a_limiter_nothing_changes() -> None:
    client, _ = _client(None)
    assert all(client.post("/ask", json=ASK).status_code == 200 for _ in range(10))


def test_the_burst_is_served_and_the_next_question_gets_429_with_retry_after() -> None:
    client, _ = _limited(burst=2)
    assert client.post("/ask", json=ASK).status_code == 200
    assert client.post("/ask", json=ASK).status_code == 200
    refused = client.post("/ask", json=ASK)
    assert refused.status_code == 429
    body = refused.json()
    assert body["error"] == "rate_limited"
    assert body["request_id"]
    assert "Try again in" in body["detail"]
    assert int(refused.headers["retry-after"]) >= 1
    assert refused.headers["cache-control"] == "no-store"


def test_a_refused_question_never_reaches_the_model() -> None:
    client, _ = _limited(burst=1)
    client.post("/ask", json=ASK)
    before = client.get("/status").json()["requests"]["answered"]
    for _ in range(5):
        assert client.post("/ask", json=ASK).status_code == 429
    assert client.get("/status").json()["requests"]["answered"] == before


def test_waiting_restores_the_allowance() -> None:
    clock = FakeClock()
    limiter = TokenBuckets(burst=1, per_minute=6, clock=clock)
    client, _ = _client(limiter)
    assert client.post("/ask", json=ASK).status_code == 200
    assert client.post("/ask", json=ASK).status_code == 429
    clock.now += 10
    assert client.post("/ask", json=ASK).status_code == 200


def test_only_questions_are_limited() -> None:
    client, _ = _limited(burst=1)
    client.post("/ask", json=ASK)
    for path in ("/health", "/ready", "/status", "/metrics", "/"):
        assert client.get(path).status_code == 200, path


def test_refusals_are_counted_for_monitoring() -> None:
    client, _ = _limited(burst=1)
    client.post("/ask", json=ASK)
    client.post("/ask", json=ASK)
    client.post("/ask", json=ASK)
    assert "bfs_rate_limited_total 2" in client.get("/metrics").text


def test_requests_without_the_key_never_use_up_anyone_s_allowance() -> None:
    clock = FakeClock()
    client, _ = _client(TokenBuckets(burst=1, per_minute=6, clock=clock), api_key=GOOD_KEY)
    for _ in range(5):
        assert client.post("/ask", json=ASK).status_code == 401
    headers = {"Authorization": f"Bearer {GOOD_KEY}"}
    assert client.post("/ask", json=ASK, headers=headers).status_code == 200
    assert client.post("/ask", json=ASK, headers=headers).status_code == 429


def test_the_refusal_is_logged_without_the_client_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    client, _ = _limited(burst=1)
    client.post("/ask", json=ASK)
    client.post("/ask", json=ASK)
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "ratelimit" in text
    assert "testclient" not in text


# --------------------------------------------------------------------------- starting the server


def test_a_bad_rate_setting_stops_the_server_from_starting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(BURST_ENV, "0")
    started: list[object] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: started.append(app))
    assert main([]) == EXIT_REFUSED
    assert "burst" in capsys.readouterr().out
    assert started == []


def test_the_server_starts_with_the_limiter_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (SWITCH_ENV, BURST_ENV, PER_MINUTE_ENV):
        monkeypatch.delenv(name, raising=False)
    started: list[object] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: started.append(app))
    assert main([]) == EXIT_OK
    assert len(started) == 1


# --------------------------------------------------------------------------- the chart


def test_the_chart_passes_the_rate_settings_to_the_pod() -> None:
    deployment = (CHART / "templates" / "deployment.yaml").read_text(encoding="utf-8")
    assert "name: BFS_RATE_BURST" in deployment
    assert "name: BFS_RATE_PER_MINUTE" in deployment
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    assert values["rateLimit"]["burst"] >= 1
    assert values["rateLimit"]["perMinute"] > 0
