"""Access key on the API, tested with a fake pipeline (no database, model or network)."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from bfs_reg_copilot.api.__main__ import EXIT_OK, EXIT_REFUSED, main
from bfs_reg_copilot.api.app import STATIC, create_app
from bfs_reg_copilot.api.auth import (
    KEY_ENV,
    MAX_KEY_CHARS,
    MIN_KEY_CHARS,
    KeyChecker,
    WeakKeyError,
)
from bfs_reg_copilot.api.schemas import Citation
from bfs_reg_copilot.api.service import AnswerService, Backend
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.types import GatewayError

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "deploy" / "helm" / "bfs-reg-copilot"
CHUNK = "A-OSFI-E23:aaaaaaaaaaaa:s001:c001"
GOOD_KEY = "kq7-" + "a1b2c3d4e5f6" * 3
WRONG_KEY = "zz9-" + "f6e5d4c3b2a1" * 3
ASK = {"question": "What does E-23 say about inventories?"}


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


def _service() -> AnswerService:
    def factory() -> Backend:
        return Backend(_Pipeline(), _Provenance(), lambda: None, "663:abc")

    return AnswerService(factory, (GatewayError,), lock_timeout_s=5.0, ready_wait_s=0.05)


def _client(api_key: str | None = GOOD_KEY) -> TestClient:
    app = create_app(_service(), {"release": "test"}, api_key=api_key)
    return TestClient(app, raise_server_exceptions=False)


def _bearer(key: str = GOOD_KEY) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


# --------------------------------------------------------------------------- the checker


def test_the_checker_accepts_only_the_exact_key_as_a_bearer_header() -> None:
    checker = KeyChecker(GOOD_KEY)
    assert checker.accepts(f"Bearer {GOOD_KEY}")
    assert checker.accepts(f"bearer {GOOD_KEY}")
    assert not checker.accepts(None)
    assert not checker.accepts("")
    assert not checker.accepts("Bearer")
    assert not checker.accepts("Bearer ")
    assert not checker.accepts(f"Bearer {WRONG_KEY}")
    assert not checker.accepts(f"Basic {GOOD_KEY}")
    assert not checker.accepts(GOOD_KEY)
    assert not checker.accepts(f"Bearer {GOOD_KEY}x")


def test_a_key_that_is_too_long_is_refused() -> None:
    with pytest.raises(WeakKeyError):
        KeyChecker("a" * (MAX_KEY_CHARS + 1))
    KeyChecker("a" * MAX_KEY_CHARS)


def test_rejecting_bad_keys_is_cheap() -> None:
    # A slow key-stretching function here would let a few bad callers starve the whole server
    # (the event loop runs this check), so 200 rejections must cost almost nothing.
    checker = KeyChecker(GOOD_KEY)
    started = time.perf_counter()
    for _ in range(200):
        assert not checker.accepts(f"Bearer {WRONG_KEY}")
    assert time.perf_counter() - started < 1.0


def test_oversize_or_padded_credentials_never_match() -> None:
    checker = KeyChecker(GOOD_KEY)
    assert not checker.accepts("Bearer " + "x" * 1_000_000)
    assert not checker.accepts(f"Bearer {GOOD_KEY}\0")
    assert not checker.accepts(f"Bearer {GOOD_KEY[:-1]}")
    assert not checker.accepts("Bearer " + GOOD_KEY * 20)


def test_a_short_key_is_refused() -> None:
    with pytest.raises(WeakKeyError):
        KeyChecker("a" * (MIN_KEY_CHARS - 1))
    KeyChecker("a" * MIN_KEY_CHARS)
    with pytest.raises(WeakKeyError):
        create_app(_service(), api_key="short")


# --------------------------------------------------------------------------- the HTTP layer


def test_without_a_configured_key_the_api_stays_open_for_local_use() -> None:
    client = _client(api_key=None)
    assert client.post("/ask", json=ASK).status_code == 200
    assert client.get("/status").status_code == 200
    assert client.get("/docs").status_code == 200


def test_ask_needs_the_key_and_the_refusal_has_the_standard_error_shape() -> None:
    response = _client().post("/ask", json=ASK)
    assert response.status_code == 401
    body = response.json()
    assert body["error"] == "unauthorized"
    assert body["request_id"]
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_wrong_or_malformed_credentials_are_refused() -> None:
    client = _client()
    for header in (
        _bearer(WRONG_KEY),
        {"Authorization": f"Basic {GOOD_KEY}"},
        {"Authorization": "Bearer "},
        {"Authorization": GOOD_KEY},
    ):
        assert client.post("/ask", json=ASK, headers=header).status_code == 401, header


def test_the_right_key_gets_through() -> None:
    client = _client()
    response = client.post("/ask", json=ASK, headers=_bearer())
    assert response.status_code == 200
    assert response.json()["outcome"] == "answered"


@pytest.mark.parametrize("path", ["/status", "/metrics"])
def test_status_and_metrics_are_protected_too(path: str) -> None:
    client = _client()
    assert client.get(path).status_code == 401
    assert client.get(path, headers=_bearer(WRONG_KEY)).status_code == 401
    assert client.get(path, headers=_bearer()).status_code == 200


@pytest.mark.parametrize("path", ["/health", "/ready", "/", "/static/app.js", "/static/app.css"])
def test_probes_and_the_page_stay_open(path: str) -> None:
    assert _client().get(path).status_code == 200


def test_the_key_is_checked_before_the_request_body() -> None:
    client = _client()
    assert client.post("/ask", json={"nonsense": 1}).status_code == 401
    assert client.post("/ask", json={"nonsense": 1}, headers=_bearer()).status_code == 422


def test_the_key_is_never_logged_or_returned(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    client = _client()
    responses = [
        client.post("/ask", json=ASK, headers=_bearer(WRONG_KEY)),
        client.post("/ask", json=ASK, headers=_bearer()),
        client.get("/status", headers=_bearer()),
    ]
    everything = "\n".join(r.getMessage() for r in caplog.records)
    for response in responses:
        everything += response.text + str(dict(response.headers))
    assert GOOD_KEY not in everything
    assert WRONG_KEY not in everything


def test_denials_are_counted_for_monitoring() -> None:
    client = _client()
    client.post("/ask", json=ASK)
    client.get("/status", headers=_bearer(WRONG_KEY))
    text = client.get("/metrics", headers=_bearer()).text
    assert "bfs_auth_failures_total 2" in text


def test_the_interactive_docs_are_off_when_a_key_is_set() -> None:
    client = _client()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404, path


# --------------------------------------------------------------------------- starting the server


def _stub_uvicorn(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    started: list[object] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: started.append(app))
    return started


def test_listening_on_a_network_address_needs_a_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    started = _stub_uvicorn(monkeypatch)
    assert main(["--host", "0.0.0.0", "--allow-remote"]) == EXIT_REFUSED  # noqa: S104
    assert KEY_ENV in capsys.readouterr().out
    assert started == []


def test_a_weak_key_stops_the_server_from_starting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(KEY_ENV, "short")
    started = _stub_uvicorn(monkeypatch)
    assert main([]) == EXIT_REFUSED
    assert "at least" in capsys.readouterr().out
    assert started == []


def test_a_strong_key_lets_it_listen_on_the_network_without_printing_the_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(KEY_ENV, GOOD_KEY)
    started = _stub_uvicorn(monkeypatch)
    assert main(["--host", "0.0.0.0", "--allow-remote"]) == EXIT_OK  # noqa: S104
    assert len(started) == 1
    captured = capsys.readouterr()
    assert GOOD_KEY not in captured.out + captured.err


def test_local_use_without_a_key_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_ENV, raising=False)
    started = _stub_uvicorn(monkeypatch)
    assert main([]) == EXIT_OK
    assert len(started) == 1


# --------------------------------------------------------------------------- the page and the chart


def test_the_page_has_a_password_field_for_the_key_and_sends_it_as_a_header() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="access-key"' in html
    assert 'type="password"' in html
    assert 'autocomplete="off"' in html
    assert "Bearer " in js
    assert "Authorization" in js


def test_the_chart_requires_the_access_key_from_a_secret() -> None:
    deployment = (CHART / "templates" / "deployment.yaml").read_text(encoding="utf-8")
    block = deployment.split("name: BFS_API_KEY")[1].split("startupProbe")[0]
    assert "secretKeyRef" in block
    assert "optional: false" in block
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    assert values["apiKey"]["existingSecret"]
    assert "value" not in values["apiKey"]
