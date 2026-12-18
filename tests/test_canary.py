"""The canary: its questions, how it judges, how it reports, and how it is deployed.

No network beyond a localhost socket, no cluster, no model. The service is a fake HTTP transport.
"""

from __future__ import annotations

import http.client
import json
import re
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from bfs_reg_copilot.canary.__main__ import (
    Config,
    config_from_env,
    run_loop,
)
from bfs_reg_copilot.canary.exporter import CanaryMetrics, make_server
from bfs_reg_copilot.canary.items import CanaryConfigError, CanaryItem, load_items
from bfs_reg_copilot.canary.runner import MAX_WAIT_S, ItemResult, judge, run_once

ROOT = Path(__file__).resolve().parents[1]
ITEMS_FILE = ROOT / "deploy" / "observability" / "canary" / "items.json"
K8S = ROOT / "deploy" / "k8s" / "observability"

CHUNK = "A-OSFI-E23:bf163d8f7ef5:s005:c000"
ANSWERABLE = CanaryItem("A-1", "answerable", "What is a model?", "answered", (CHUNK,))
REFUSAL = CanaryItem("R-1", "refusal", "What is the US rule?", "refused", ())


def _reply(outcome: str, chunks: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"outcome": outcome, "citations": [{"chunk_id": c} for c in chunks]}


# ---------------------------------------------------------------------------- the questions


def test_the_shipped_questions_load_and_cover_every_source_and_the_refusals() -> None:
    items = load_items(ITEMS_FILE)
    assert len(items) == 10
    assert len({i.id for i in items}) == 10
    answerable = [i for i in items if i.kind == "answerable"]
    assert len(answerable) == 7
    assert len({i.supporting_chunks[0].split(":")[0] for i in answerable}) == 7  # one per page
    assert sum(i.kind == "refusal" for i in items) == 3


def test_the_shipped_questions_are_exactly_the_gold_sets_and_only_from_dev() -> None:
    data = json.loads(ITEMS_FILE.read_text(encoding="utf-8"))
    gold = yaml.safe_load((ROOT / data["gold_file"]).read_text(encoding="utf-8"))
    by_id = {i["id"]: i for i in gold["items"]}
    for item in data["items"]:
        source = by_id[item["id"]]
        assert source["split"] == "dev", item["id"]  # the holdout is never used for monitoring
        assert source["question"] == item["question"], item["id"]
        assert source["kind"] == item["kind"], item["id"]
        assert source.get("supporting_chunks", []) == item["supporting_chunks"], item["id"]


def _write(tmp_path: Path, items: list[dict[str, Any]], version: int = 1) -> Path:
    path = tmp_path / "items.json"
    path.write_text(json.dumps({"version": version, "items": items}), encoding="utf-8")
    return path


def _good(**over: Any) -> dict[str, Any]:
    base = {
        "id": "A-1",
        "kind": "answerable",
        "question": "Q?",
        "expect": "answered",
        "supporting_chunks": [CHUNK],
    }
    return {**base, **over}


@pytest.mark.parametrize(
    "bad",
    [
        _good(id="has space"),
        _good(id='quote"inject'),
        _good(kind="refusal"),  # kind and expect disagree
        _good(supporting_chunks=[]),  # answerable with nothing to check
        _good(kind="refusal", expect="refused", supporting_chunks=[CHUNK]),
        _good(question=""),
        _good(question="x" * 1001),
        _good(supporting_chunks="not a list"),
    ],
)
def test_unusable_items_are_refused_at_load(tmp_path: Path, bad: dict[str, Any]) -> None:
    with pytest.raises(CanaryConfigError):
        load_items(_write(tmp_path, [bad]))


def test_other_unusable_files_are_refused(tmp_path: Path) -> None:
    with pytest.raises(CanaryConfigError, match="duplicate"):
        load_items(_write(tmp_path, [_good(), _good()]))
    with pytest.raises(CanaryConfigError, match="no items"):
        load_items(_write(tmp_path, []))
    with pytest.raises(CanaryConfigError, match="version 1"):
        load_items(_write(tmp_path, [_good()], version=2))
    with pytest.raises(CanaryConfigError, match="cannot read"):
        load_items(tmp_path / "missing.json")


# ---------------------------------------------------------------------------- judging


@pytest.mark.parametrize(
    ("item", "status", "body", "expected"),
    [
        (ANSWERABLE, 200, _reply("answered", (CHUNK,)), ("pass", "ok")),
        (ANSWERABLE, 200, _reply("answered", ("other:chunk", CHUNK)), ("pass", "ok")),
        (ANSWERABLE, 200, _reply("answered", ("other:chunk",)), ("fail", "wrong_passage")),
        (ANSWERABLE, 200, _reply("answered"), ("fail", "wrong_passage")),
        (ANSWERABLE, 200, _reply("refused"), ("fail", "outcome_refused")),
        (ANSWERABLE, 200, _reply("uncited"), ("fail", "outcome_uncited")),
        (REFUSAL, 200, _reply("refused"), ("pass", "ok")),
        (REFUSAL, 200, _reply("answered", (CHUNK,)), ("fail", "should_have_refused")),
        (ANSWERABLE, 401, {}, ("error", "http_401")),
        (ANSWERABLE, 429, {}, ("error", "http_429")),
        (ANSWERABLE, 502, {}, ("error", "http_502")),
        (ANSWERABLE, 503, {}, ("error", "http_503")),
        (ANSWERABLE, 200, ["not", "an", "object"], ("error", "bad_reply")),
        (ANSWERABLE, 200, {"outcome": 7}, ("error", "bad_reply")),
        (ANSWERABLE, 200, {"outcome": "answered", "citations": "oops"}, ("fail", "wrong_passage")),
    ],
)
def test_judging(item: CanaryItem, status: int, body: Any, expected: tuple[str, str]) -> None:
    assert judge(item, status, body) == expected


# ---------------------------------------------------------------------------- asking


KEY = "k" * 43


def _client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_a_pass_sends_the_key_and_each_question_and_waits_between_them() -> None:
    seen: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        asked = json.loads(request.content)["question"]
        return httpx.Response(
            200, json=_reply("answered", (CHUNK,)) if "model" in asked else _reply("refused")
        )

    results = run_once(
        _client(handler), "http://svc", KEY, (ANSWERABLE, REFUSAL), 35.0, sleeps.append
    )
    assert [r.result for r in results] == ["pass", "pass"]
    assert [r.request.url.path for r in [type("R", (), {"request": q})() for q in seen]] == [
        "/ask",
        "/ask",
    ]
    assert all(q.headers["authorization"] == f"Bearer {KEY}" for q in seen)
    assert sleeps == [35.0]  # between the two questions, not before the first or after the last


def test_a_busy_service_is_waited_for_once_then_the_second_answer_counts() -> None:
    calls = [
        httpx.Response(429, headers={"retry-after": "42"}),
        httpx.Response(200, json=_reply("refused")),
    ]
    sleeps: list[float] = []
    results = run_once(
        _client(lambda r: calls.pop(0)), "http://svc", KEY, (REFUSAL,), 35.0, sleeps.append
    )
    assert results[0].result == "pass"
    assert sleeps == [42.0]


def test_two_refusals_in_a_row_are_an_error_not_a_loop() -> None:
    count = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        count["n"] += 1
        return httpx.Response(503, json={})

    results = run_once(_client(handler), "http://svc", KEY, (REFUSAL,), 35.0, lambda s: None)
    assert (results[0].result, results[0].detail) == ("error", "http_503")
    assert count["n"] == 2


def test_a_huge_retry_after_is_capped() -> None:
    sleeps: list[float] = []
    calls = [
        httpx.Response(429, headers={"retry-after": "99999"}),
        httpx.Response(200, json=_reply("refused")),
    ]
    run_once(_client(lambda r: calls.pop(0)), "http://svc", KEY, (REFUSAL,), 35.0, sleeps.append)
    assert sleeps == [MAX_WAIT_S]


def test_unreachable_and_slow_services_are_errors_with_fixed_reasons() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("secret-host.internal refused the connection")

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("took too long")

    down = run_once(_client(refuse), "http://svc", KEY, (REFUSAL,), 1.0, lambda s: None)[0]
    late = run_once(_client(slow), "http://svc", KEY, (REFUSAL,), 1.0, lambda s: None)[0]
    assert (down.result, down.detail) == ("error", "unreachable")
    assert (late.result, late.detail) == ("error", "timeout")
    assert "secret-host" not in repr(down)  # nothing from the exception text is kept


def test_results_hold_no_question_or_answer_text() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"outcome": "answered", "answer": "SECRET ANSWER", "citations": []}
        )

    result = run_once(_client(handler), "http://svc", KEY, (ANSWERABLE,), 1.0, lambda s: None)[0]
    assert "SECRET" not in repr(result)
    assert ANSWERABLE.question not in repr(result)


# ---------------------------------------------------------------------------- reporting


def _result(item_id: str, kind: str, result: str, seconds: float = 20.0) -> ItemResult:
    return ItemResult(item_id, kind, result, "x", seconds)  # type: ignore[arg-type]


def test_nothing_is_reported_before_the_first_pass() -> None:
    text = CanaryMetrics().render()
    assert "bfs_canary_runs_total 0" in text
    assert "bfs_canary_last_run_timestamp_seconds" not in text
    assert "bfs_canary_pass_ratio" not in text


def test_the_ratio_leaves_errors_out_and_each_question_has_one_hot_results() -> None:
    metrics = CanaryMetrics(clock=lambda: 1_800_000_000.0)
    metrics.record_run(
        [
            _result("A-1", "answerable", "pass"),
            _result("A-2", "answerable", "fail"),
            _result("R-1", "refusal", "pass"),
            _result("R-2", "refusal", "error"),
        ],
        duration_s=300.0,
    )
    text = metrics.render()
    assert "bfs_canary_pass_ratio 0.6667" in text  # 2 of 3; the error is not evidence
    assert "bfs_canary_errors 1" in text
    assert "bfs_canary_items 4" in text
    assert "bfs_canary_last_run_timestamp_seconds 1800000000" in text
    one = 'bfs_canary_item_result{id="A-2",kind="answerable",result="fail",known_gap="false"}'
    assert f"{one} 1" in text
    assert (
        'bfs_canary_item_result{id="A-2",kind="answerable",result="pass",known_gap="false"} 0'
        in text
    )
    assert 'bfs_canary_item_latency_seconds{id="A-1"} 20.0' in text


def test_a_pass_made_only_of_errors_has_no_ratio_rather_than_a_false_zero() -> None:
    metrics = CanaryMetrics()
    metrics.record_run([_result("A-1", "answerable", "error")], 1.0)
    assert "bfs_canary_pass_ratio" not in metrics.render()


def test_every_line_is_valid_prometheus_text() -> None:
    metrics = CanaryMetrics()
    metrics.record_run([_result("A-1", "answerable", "pass")], 1.0)
    for line in metrics.render().splitlines():
        assert re.match(r"^(# (HELP|TYPE) \S+ .+|[a-z_]+(\{[^}]*\})? [-0-9.e+]+)$", line), line


def test_the_server_serves_metrics_health_and_nothing_else() -> None:
    metrics = CanaryMetrics()
    server = make_server(metrics, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        for path, status, needle in (
            ("/metrics", 200, "bfs_canary_runs_total"),
            ("/healthz", 200, "ok"),
            ("/admin", 404, "not found"),
        ):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", path)
            response = conn.getresponse()
            assert response.status == status
            assert needle in response.read().decode()
            conn.close()
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------- settings and loop


def _env(**over: str) -> dict[str, str]:
    base = {
        "BFS_CANARY_URL": "http://svc:80/",
        "BFS_CANARY_API_KEY": KEY,
        "BFS_CANARY_ITEMS": "/x.json",
    }
    return {**base, **over}


def test_settings_have_safe_defaults() -> None:
    config = config_from_env(_env())
    assert config.url == "http://svc:80"
    assert config.interval_s == 21600.0
    assert config.pace_s == 35.0
    assert config.port == 9100


@pytest.mark.parametrize(
    "env",
    [
        {},
        _env(BFS_CANARY_URL="svc"),
        _env(BFS_CANARY_API_KEY=""),
        _env(BFS_CANARY_ITEMS=""),
        _env(BFS_CANARY_INTERVAL_S="60"),  # would hammer a one-at-a-time service
        _env(BFS_CANARY_INTERVAL_S="soon"),
        _env(BFS_CANARY_PACE_S="0"),
    ],
)
def test_unusable_settings_are_refused_without_echoing_the_key(env: dict[str, str]) -> None:
    with pytest.raises(CanaryConfigError) as raised:
        config_from_env(env)
    assert KEY not in str(raised.value)


def test_the_loop_waits_then_runs_a_pass_records_it_and_stops_when_told() -> None:
    stop = threading.Event()
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["question"])
        if len(asked) == 2:
            stop.set()  # told to stop during the first pass
        return httpx.Response(200, json=_reply("refused"))

    config = Config("http://svc", KEY, Path("x"), 0.01, 0.0, 0.0, 5.0, 9100)
    metrics = CanaryMetrics()
    run_loop(config, (REFUSAL, REFUSAL), _client(handler), metrics, stop, sleep=lambda s: None)
    assert len(asked) == 2
    assert "bfs_canary_runs_total 1" in metrics.render()


# ---------------------------------------------------------------------------- how it is deployed


def _docs(name: str) -> list[dict[str, Any]]:
    return [d for d in yaml.safe_load_all((K8S / name).read_text(encoding="utf-8")) if d]


def _canary_pod() -> dict[str, Any]:
    deployment = next(d for d in _docs("canary.yaml") if d["kind"] == "Deployment")
    return dict(deployment["spec"]["template"]["spec"])


def test_the_canary_pod_is_hardened_and_holds_no_secret_value() -> None:
    pod = _canary_pod()
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    container = pod["containers"][0]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]
    assert container["resources"]["limits"]["memory"]
    key = next(e for e in container["env"] if e["name"] == "BFS_CANARY_API_KEY")
    assert "value" not in key
    assert key["valueFrom"]["secretKeyRef"] == {"name": "bfs-api", "key": "key", "optional": False}


def test_the_canary_runs_the_services_image_and_its_own_entry_point() -> None:
    container = _canary_pod()["containers"][0]
    assert container["image"] == "bfs-reg-copilot:dev"
    assert container["command"] == ["python", "-m", "bfs_reg_copilot.canary"]
    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["BFS_CANARY_URL"] == "http://bfs-bfs-reg-copilot:80"
    assert float(env["BFS_CANARY_INTERVAL_S"] or 0) >= 600
    assert float(env["BFS_CANARY_PACE_S"] or 0) >= 30  # the service allows two questions a minute


def test_the_canary_may_only_ask_the_service_and_be_read_by_prometheus() -> None:
    policy = next(d for d in _docs("networkpolicy.yaml") if d["metadata"]["name"] == "bfs-canary")[
        "spec"
    ]
    assert set(policy["policyTypes"]) == {"Ingress", "Egress"}
    sender = policy["ingress"][0]["from"][0]["podSelector"]["matchLabels"]
    assert sender == {"app.kubernetes.io/name": "bfs-prometheus"}
    ports = {p["port"] for r in policy["egress"] for p in r["ports"]}
    assert ports == {53, 8000}
    assert "ipBlock" not in yaml.safe_dump(policy)


def test_prometheus_scrapes_the_canary_without_a_key() -> None:
    config = yaml.safe_load(
        (ROOT / "deploy/observability/prometheus/prometheus.yml").read_text(encoding="utf-8")
    )
    job = next(j for j in config["scrape_configs"] if j["job_name"] == "bfs-canary")
    assert job["static_configs"][0]["targets"] == ["bfs-canary:9100"]
    assert "authorization" not in job


def test_the_canary_alerts_exist_and_the_dashboard_shows_the_canary() -> None:
    rules = yaml.safe_load(
        (ROOT / "deploy/observability/prometheus/rules.yml").read_text(encoding="utf-8")
    )
    names = {r["alert"] for g in rules["groups"] for r in g["rules"]}
    assert {"BfsCanaryDown", "BfsCanaryStale", "BfsCanaryQualityDrop", "BfsCanaryErrors"} <= names
    dashboard = json.loads(
        (ROOT / "deploy/observability/grafana/dashboards/bfs-overview.json").read_text(
            encoding="utf-8"
        )
    )
    titles = " | ".join(p["title"] for p in dashboard["panels"])
    assert "Canary pass ratio" in titles
    assert "Canary questions" in titles


def test_the_port_setting_cannot_collide_with_a_kubernetes_service_variable() -> None:
    """Kubernetes sets <SERVICE>_PORT for a Service; ours is named bfs-canary (F-33)."""
    source = (ROOT / "src/bfs_reg_copilot/canary/__main__.py").read_text(encoding="utf-8")
    assert '"BFS_CANARY_PORT"' not in source
    assert "BFS_CANARY_METRICS_PORT" in source
    docs = list(yaml.safe_load_all((K8S / "canary.yaml").read_text(encoding="utf-8")))
    deployment = next(d for d in docs if d["kind"] == "Deployment")
    assert deployment["spec"]["template"]["spec"]["enableServiceLinks"] is False


# ---------------------------------------------------------------------------- known gaps (F-34)

KNOWN_GAP_IDS = {"G-E23-003", "G-E21-002", "G-RBA-D03"}


def _gap_result(item_id: str, result: str, gap: bool) -> ItemResult:
    return ItemResult(item_id, "answerable", result, "x", 10.0, gap)  # type: ignore[arg-type]


def test_a_known_gap_is_a_short_reason_on_an_answerable_question_only() -> None:
    items = {i.id: i for i in load_items(ITEMS_FILE)}
    assert {i for i, it in items.items() if it.known_gap} == KNOWN_GAP_IDS
    for item_id in KNOWN_GAP_IDS:
        assert items[item_id].kind == "answerable"
        assert 20 <= len(items[item_id].known_gap) <= 200
    assert all(not it.known_gap for it in items.values() if it.kind == "refusal")


def test_every_known_gap_is_on_record_in_the_findings() -> None:
    doc = (ROOT / "docs/25-phase-4-productionise.md").read_text(encoding="utf-8")
    assert "F-34" in doc
    for item_id in KNOWN_GAP_IDS:
        assert item_id in doc.split("F-34")[-1], item_id  # a flag with no record is a way to hide


@pytest.mark.parametrize(
    "extra",
    [{"known_gap": 5}, {"known_gap": "x" * 201}],
)
def test_a_bad_known_gap_is_refused_at_load(tmp_path: Path, extra: dict[str, Any]) -> None:
    data = json.loads(ITEMS_FILE.read_text(encoding="utf-8"))
    data["items"][0].update(extra)
    path = tmp_path / "items.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CanaryConfigError):
        load_items(path)


def test_a_refusal_can_never_be_a_known_gap(tmp_path: Path) -> None:
    data = json.loads(ITEMS_FILE.read_text(encoding="utf-8"))
    refusal = next(i for i in data["items"] if i["kind"] == "refusal")
    refusal["known_gap"] = "excused"
    path = tmp_path / "items.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CanaryConfigError, match="only answerable"):
        load_items(path)


def test_a_known_gap_does_not_hide_or_cause_a_regression() -> None:
    metrics = CanaryMetrics()
    metrics.record_run(
        [
            _gap_result("A-1", "pass", False),
            _gap_result("A-2", "pass", False),
            _gap_result("G-1", "fail", True),
        ],
        1.0,
    )
    text = metrics.render()
    assert "bfs_canary_pass_ratio 1.0000" in text  # the regression signal is clean
    assert "bfs_canary_pass_ratio_all 0.6667" in text  # the honest total is not
    assert "bfs_canary_known_gap_items 1" in text
    assert 'id="G-1",kind="answerable",result="fail",known_gap="true"} 1' in text


def test_a_new_failure_next_to_a_known_gap_is_a_regression() -> None:
    metrics = CanaryMetrics()
    metrics.record_run(
        [
            _gap_result("A-1", "pass", False),
            _gap_result("A-2", "fail", False),
            _gap_result("G-1", "fail", True),
        ],
        1.0,
    )
    assert "bfs_canary_pass_ratio 0.5000" in metrics.render()


def test_the_alert_fires_on_any_regression_and_the_dashboard_shows_both_ratios() -> None:
    rules = yaml.safe_load(
        (ROOT / "deploy/observability/prometheus/rules.yml").read_text(encoding="utf-8")
    )
    drop = next(
        r for g in rules["groups"] for r in g["rules"] if r["alert"] == "BfsCanaryQualityDrop"
    )
    assert drop["expr"].strip() == "bfs_canary_pass_ratio < 1"
    dashboard = json.loads(
        (ROOT / "deploy/observability/grafana/dashboards/bfs-overview.json").read_text(
            encoding="utf-8"
        )
    )
    exprs = {t["expr"] for p in dashboard["panels"] for t in p["targets"]}
    assert {"bfs_canary_pass_ratio", "bfs_canary_pass_ratio_all"} <= exprs
