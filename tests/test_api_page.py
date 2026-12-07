"""The web page, /status and /metrics, tested with a fake pipeline (no database or model)."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bfs_reg_copilot.api import backend as backend_module
from bfs_reg_copilot.api.app import STATIC, create_app
from bfs_reg_copilot.api.metrics import BUCKETS, Metrics, percentile
from bfs_reg_copilot.api.schemas import Citation
from bfs_reg_copilot.api.service import AnswerService, Backend
from bfs_reg_copilot.api.status import runtime_info
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.types import GatewayError
from bfs_reg_copilot.store import db

CHUNK = "A-OSFI-E23:aaaaaaaaaaaa:s001:c001"
SECRET_QUESTION = "Does Acme Bank account 12345 breach E-23?"  # noqa: S105


class _Provenance:
    def lookup(self, chunk_ids: Sequence[str]) -> dict[str, Citation]:
        return {
            c: Citation(
                chunk_id=c,
                source_id="A-OSFI-E23",
                section_path=["E-23", "Scope"],
                page_title="Guideline E-23",
                url="https://example.test/e23",
                retrieved_at=datetime(2026, 11, 1, tzinfo=UTC),
                date_modified="2025-09-11",
                raw_sha256="a" * 64,
            )
            for c in chunk_ids
        }


class _Pipeline:
    def __init__(self, answer: PipelineAnswer | Exception) -> None:
        self.result = answer
        self.gate: threading.Event | None = None
        self.entered = threading.Event()

    def answer(self, question: str) -> PipelineAnswer:
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(timeout=5)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def check_ready(self) -> None:
        return None


def _answer(refused: bool = False, cited: Sequence[str] = (CHUNK,)) -> PipelineAnswer:
    return PipelineAnswer(
        text="An answer.", refused=refused, cited_chunks=tuple(cited), retrieved_chunks=(CHUNK,)
    )


def _client(
    answer: PipelineAnswer | Exception | None = None,
    fingerprint: str | None = "663:abc",
    ready_wait_s: float = 0.05,
) -> tuple[TestClient, _Pipeline]:
    pipeline = _Pipeline(answer if answer is not None else _answer())

    def factory() -> Backend:
        return Backend(pipeline, _Provenance(), lambda: None, fingerprint)

    service = AnswerService(factory, (GatewayError,), lock_timeout_s=5.0, ready_wait_s=ready_wait_s)
    app = create_app(service, {"release": "test", "generator": "fake"})
    return TestClient(app, raise_server_exceptions=False), pipeline


# --------------------------------------------------------------------------- the page


class _PageAudit(HTMLParser):
    """Collects what the page loads or runs, with a real HTML parser (no regular expressions)."""

    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[tuple[dict[str, str | None], str]] = []
        self.external: list[str] = []
        self.handlers: list[str] = []
        self._script: dict[str, str | None] | None = None
        self._body = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        for name, value in attributes.items():
            if name.startswith("on"):
                self.handlers.append(name)
            target = (value or "").lower()
            if name in ("src", "href") and target.startswith(("http:", "https:", "//")):
                self.external.append(target)
        if tag == "script":
            self._script = attributes
            self._body = ""

    def handle_data(self, data: str) -> None:
        if self._script is not None:
            self._body += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._script is not None:
            self.scripts.append((self._script, self._body))
            self._script = None


def test_the_page_is_served_with_a_strict_content_security_policy() -> None:
    client, _ = _client()
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    csp = response.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert "unsafe-eval" not in csp
    assert "frame-ancestors 'none'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_the_page_has_no_inline_script_and_no_third_party_resources() -> None:
    audit = _PageAudit()
    audit.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    audit.close()
    assert audit.scripts, "the page needs its script"
    for attrs, body in audit.scripts:
        assert attrs.get("src") == "/static/app.js"
        assert not body.strip(), "no inline script: the content security policy forbids it"
    assert not audit.external, "no external resources"
    assert not audit.handlers, "no inline event handlers"


def test_the_page_script_never_inserts_server_text_as_html() -> None:
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for banned in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
        "localStorage",
        "sessionStorage",
        "document.cookie",
    ):
        assert banned not in js, f"app.js must not use {banned}"
    assert "textContent" in js
    assert "https:" in js, "links are set only for https addresses"


def test_the_page_notice_states_the_limits_and_the_citation_conditions() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "not legal advice" in html
    assert "not affiliated with OSFI or FINTRAC" in html
    assert "check every answer against the cited passage" in html
    assert "retrieved on the date shown" in html


@pytest.mark.parametrize(
    ("path", "kind"), [("/static/app.js", "text/javascript"), ("/static/app.css", "text/css")]
)
def test_assets_are_served_with_the_right_type(path: str, kind: str) -> None:
    client, _ = _client()
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(kind)
    assert response.headers["x-content-type-options"] == "nosniff"


def test_only_the_three_page_files_can_be_fetched() -> None:
    client, _ = _client()
    assert client.get("/static/../pyproject.toml").status_code == 404
    assert client.get("/static/other.js").status_code == 404


def test_api_responses_are_not_cached_and_the_docs_page_still_works() -> None:
    client, _ = _client()
    assert client.get("/health").headers["cache-control"] == "no-store"
    assert client.post("/ask", json={"question": "q"}).headers["cache-control"] == "no-store"
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "content-security-policy" not in docs.headers  # the strict policy is for our page only


def test_static_files_exist_in_the_package() -> None:
    for name in ("index.html", "app.js", "app.css"):
        assert (Path(STATIC) / name).is_file()


# --------------------------------------------------------------------------- /status and /metrics


def test_status_reports_what_is_running_without_touching_dependencies() -> None:
    client, _ = _client()
    body = client.get("/status").json()
    assert body["release"] == "test"
    assert body["generator"] == "fake"
    assert body["corpus_fingerprint"] is None  # nothing built yet: /status never builds a backend
    assert body["requests"]["answered"] == 0
    assert body["latency"] == {"count": 0, "p50": None, "p95": None}


def test_status_counts_questions_and_shows_the_corpus_after_the_first_one() -> None:
    client, _ = _client()
    client.post("/ask", json={"question": SECRET_QUESTION})
    body = client.get("/status").json()
    assert body["requests"]["answered"] == 1
    assert body["latency"]["count"] == 1
    assert body["corpus_fingerprint"] == "663:abc"
    assert SECRET_QUESTION not in str(body)


def test_metrics_are_prometheus_text_and_hold_no_question_text() -> None:
    client, _ = _client()
    client.post("/ask", json={"question": SECRET_QUESTION})
    client.post("/ask", json={"question": "q"})
    response = client.get("/metrics")
    assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
    text = response.text
    assert 'bfs_ask_requests_total{outcome="answered"} 2' in text
    assert "bfs_ask_duration_seconds_count 2" in text
    assert 'bfs_ask_duration_seconds_bucket{le="+Inf"} 2' in text
    assert "bfs_ask_citations_total 2" in text
    assert 'bfs_info{generator="fake",release="test"} 1' in text
    assert "# TYPE bfs_ask_duration_seconds histogram" in text
    assert SECRET_QUESTION not in text
    assert "An answer." not in text


def test_failures_are_counted_by_kind() -> None:
    client, _ = _client(GatewayError("down"))
    client.post("/ask", json={"question": "q"})
    text = client.get("/metrics").text
    assert 'bfs_ask_requests_total{outcome="dependency_unavailable"} 1' in text
    assert 'bfs_ask_requests_total{outcome="answered"} 0' in text


def test_a_refusal_is_counted_as_refused_with_no_citations() -> None:
    client, _ = _client(_answer(refused=True, cited=()))
    client.post("/ask", json={"question": "q"})
    text = client.get("/metrics").text
    assert 'bfs_ask_requests_total{outcome="refused"} 1' in text
    assert "bfs_ask_citations_total 0" in text


def test_readiness_checks_are_counted() -> None:
    client, _ = _client()
    assert client.get("/ready").status_code == 200
    assert 'bfs_ready_checks_total{result="ok"} 1' in client.get("/metrics").text


# --------------------------------------------------------------------------- readiness under load


def test_ready_does_not_hang_while_a_question_is_being_answered() -> None:
    client, pipeline = _client()
    pipeline.gate = threading.Event()
    worker = threading.Thread(target=lambda: client.post("/ask", json={"question": "q"}))
    worker.start()
    assert pipeline.entered.wait(timeout=5)
    other = TestClient(client.app, raise_server_exceptions=False)
    assert other.get("/ready").status_code == 200  # busy means in use, and working
    pipeline.gate.set()
    worker.join(timeout=5)


# --------------------------------------------------------------------------- the metrics unit


def test_histogram_buckets_are_cumulative() -> None:
    m = Metrics()
    for seconds in (0.2, 0.7, 3.0, 100.0):
        m.record_ask("answered", seconds)
    lines = {
        line.split(" ")[0]: int(line.split(" ")[1])
        for line in m.render().splitlines()
        if line.startswith("bfs_ask_duration_seconds_bucket")
    }
    assert lines['bfs_ask_duration_seconds_bucket{le="0.5"}'] == 1
    assert lines['bfs_ask_duration_seconds_bucket{le="1"}'] == 2
    assert lines['bfs_ask_duration_seconds_bucket{le="5"}'] == 3
    assert lines['bfs_ask_duration_seconds_bucket{le="60"}'] == 3
    assert lines['bfs_ask_duration_seconds_bucket{le="+Inf"}'] == 4
    assert len(BUCKETS) == 8


def test_an_unknown_outcome_is_counted_as_internal_so_labels_stay_bounded() -> None:
    m = Metrics()
    m.record_ask("something new", 1.0)
    assert 'bfs_ask_requests_total{outcome="internal"} 1' in m.render()


def test_label_values_are_escaped() -> None:
    m = Metrics({"generator": 'a"b\\c\nd'})
    assert 'generator="a\\"b\\\\c\\nd"' in m.render()


def test_percentiles_use_nearest_rank() -> None:
    values = [float(n) for n in range(1, 101)]
    assert percentile(values, 0.50) == 50.0
    assert percentile(values, 0.95) == 95.0
    assert percentile([], 0.95) is None
    assert percentile([7.0], 0.95) == 7.0


def test_the_recent_window_is_bounded() -> None:
    m = Metrics()
    for _ in range(500):
        m.record_ask("answered", 1.0)
    assert m.snapshot()["latency"]["count"] == 200


# --------------------------------------------------------------------------- the guard default


class _Conn:
    closed = False

    def close(self) -> None:
        self.closed = True


def _stub_build(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    conn = _Conn()

    def fake_build(c: object, **kwargs: Any) -> object:
        seen.update(kwargs)
        return _Pipeline(_answer())

    monkeypatch.setattr(db, "connect", lambda: conn)
    monkeypatch.setattr(backend_module, "build_baseline", fake_build)
    monkeypatch.setattr(backend_module, "corpus_fingerprint", lambda c: "663:test")
    return seen


def test_the_service_runs_with_the_output_guard_on_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BFS_GUARD", raising=False)
    seen = _stub_build(monkeypatch)
    backend = backend_module.build_backend()
    assert seen["guard"] is True
    assert backend.corpus_fingerprint == "663:test"
    assert runtime_info()["guard"] == "on"


def test_the_guard_can_be_switched_off_only_by_an_explicit_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BFS_GUARD", "0")
    seen = _stub_build(monkeypatch)
    backend_module.build_backend()
    assert seen["guard"] is False
    assert runtime_info()["guard"] == "off"


def test_runtime_info_names_the_release_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BFS_RELEASE", "rc-2")
    info = runtime_info()
    assert info["release"] == "rc-2"
    assert info["generator"] == "qwen2.5:7b"
    assert info["embedding_model"] == "bge-m3"
    assert info["chunker_version"] == "2"
