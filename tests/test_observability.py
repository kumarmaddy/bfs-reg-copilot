"""The monitoring stack as files (slice 4-8b): what it runs, who may reach it, and what it watches.

Nothing here starts a cluster. It checks the files for the properties that matter: images pinned by
digest, no secrets in the files, hardened containers, narrow network rules, and that every alert and
dashboard panel refers only to metrics the service really exposes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from bfs_reg_copilot.api.metrics import Metrics
from bfs_reg_copilot.canary.exporter import CanaryMetrics
from bfs_reg_copilot.canary.runner import ItemResult

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "deploy" / "observability"
K8S = ROOT / "deploy" / "k8s" / "observability"
IMAGE = re.compile(r"^[a-z0-9./_-]+:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}$")


def _docs(name: str) -> list[dict[str, Any]]:
    return [d for d in yaml.safe_load_all((K8S / name).read_text(encoding="utf-8")) if d]


def _deployment(name: str) -> dict[str, Any]:
    return next(d for d in _docs(name) if d["kind"] == "Deployment")


def _containers(name: str) -> list[dict[str, Any]]:
    return list(_deployment(name)["spec"]["template"]["spec"]["containers"])


def _exposed_metric_names() -> set[str]:
    metrics = Metrics({"release": "test"})
    metrics.record_ready(True)  # the readiness gauge only appears after the first check
    canary = CanaryMetrics()  # its gauges appear only after a pass
    canary.record_run([ItemResult("x", "answerable", "pass", "ok", 1.0)], 1.0)
    names = set()
    for line in (metrics.render() + canary.render()).splitlines():
        match = re.match(r"# TYPE (\S+) (\S+)", line)
        if match:
            name, kind = match.groups()
            names.add(name)
            if kind == "histogram":
                names |= {f"{name}_bucket", f"{name}_sum", f"{name}_count"}
    return names


def _bfs_names(expr: str) -> set[str]:
    return set(re.findall(r"\bbfs_[a-z_]+", expr))


# ---------------------------------------------------------------------------- images and containers


@pytest.mark.parametrize("name", ["prometheus.yaml", "grafana.yaml"])
def test_images_are_pinned_by_digest_with_a_readable_tag(name: str) -> None:
    for container in _containers(name):
        image = container["image"]
        assert IMAGE.match(image), image
        assert ":latest" not in image


@pytest.mark.parametrize("name", ["prometheus.yaml", "grafana.yaml"])
def test_containers_are_hardened(name: str) -> None:
    spec = _deployment(name)["spec"]["template"]["spec"]
    assert spec["automountServiceAccountToken"] is False
    assert spec["securityContext"]["runAsNonRoot"] is True
    assert spec["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
    for container in spec["containers"]:
        context = container["securityContext"]
        assert context["allowPrivilegeEscalation"] is False
        assert context["readOnlyRootFilesystem"] is True
        assert context["capabilities"]["drop"] == ["ALL"]
        assert container["resources"]["limits"]["memory"]
        assert container["resources"]["requests"]["cpu"]
        assert container["readinessProbe"]
        assert container["livenessProbe"]


@pytest.mark.parametrize("name", ["prometheus.yaml", "grafana.yaml"])
def test_one_pod_owns_its_data_so_updates_replace_rather_than_overlap(name: str) -> None:
    deployment = _deployment(name)
    assert deployment["spec"]["replicas"] == 1
    assert deployment["spec"]["strategy"]["type"] == "Recreate"


def test_no_password_or_key_is_written_in_any_manifest() -> None:
    for path in K8S.glob("*.yaml"):
        for doc in _docs(path.name):
            if doc["kind"] != "Deployment":
                continue
            for container in doc["spec"]["template"]["spec"]["containers"]:
                for env in container.get("env", []):
                    if re.search(r"PASS|SECRET|KEY|TOKEN", env["name"]):
                        assert "valueFrom" in env, env["name"]
                        assert "value" not in env, env["name"]


# ---------------------------------------------------------------------------- Prometheus


def test_prometheus_scrapes_the_service_with_the_key_read_from_a_mounted_file() -> None:
    config = yaml.safe_load((OBS / "prometheus" / "prometheus.yml").read_text(encoding="utf-8"))
    job = next(j for j in config["scrape_configs"] if j["job_name"] == "bfs-reg-copilot")
    assert job["metrics_path"] == "/metrics"
    assert job["authorization"]["type"] == "Bearer"
    assert "credentials_file" in job["authorization"]
    assert "credentials" not in job["authorization"]  # never the key itself
    assert job["static_configs"][0]["targets"] == ["bfs-bfs-reg-copilot:80"]
    assert "/etc/prometheus/rules.yml" in config["rule_files"]


def test_the_key_file_comes_from_the_existing_secret_and_nothing_else() -> None:
    spec = _deployment("prometheus.yaml")["spec"]["template"]["spec"]
    secret = next(v for v in spec["volumes"] if "secret" in v)["secret"]
    assert secret["secretName"] == "bfs-api"
    assert secret["items"] == [{"key": "key", "path": "key"}]
    config = yaml.safe_load((OBS / "prometheus" / "prometheus.yml").read_text(encoding="utf-8"))
    job = next(j for j in config["scrape_configs"] if j["job_name"] == "bfs-reg-copilot")
    mount = next(
        m for m in _containers("prometheus.yaml")[0]["volumeMounts"] if "bfs-api" in m["mountPath"]
    )
    assert job["authorization"]["credentials_file"] == f"{mount['mountPath']}/key"
    assert mount["readOnly"] is True


def test_prometheus_has_no_admin_or_lifecycle_endpoints_and_bounded_storage() -> None:
    args = _containers("prometheus.yaml")[0]["args"]
    assert not any("admin-api" in a or "enable-lifecycle" in a for a in args)
    assert any(a.startswith("--storage.tsdb.retention.time=") for a in args)
    volumes = _deployment("prometheus.yaml")["spec"]["template"]["spec"]["volumes"]
    data = next(v for v in volumes if v["name"] == "data")
    assert data["emptyDir"]["sizeLimit"]


def test_the_service_name_matches_what_grafana_is_told() -> None:
    service = next(d for d in _docs("prometheus.yaml") if d["kind"] == "Service")
    assert service["metadata"]["name"] == "bfs-prometheus"
    assert service["spec"]["ports"][0]["port"] == 9090
    source = yaml.safe_load(
        (OBS / "grafana" / "datasources" / "datasource.yml").read_text(encoding="utf-8")
    )["datasources"][0]
    assert source["url"] == "http://bfs-prometheus:9090"
    assert source["editable"] is False


# ---------------------------------------------------------------------------- Grafana


def test_grafana_is_closed_by_default_and_phones_nobody() -> None:
    env = {e["name"]: e for e in _containers("grafana.yaml")[0]["env"]}
    assert env["GF_AUTH_ANONYMOUS_ENABLED"]["value"] == "false"
    assert env["GF_USERS_ALLOW_SIGN_UP"]["value"] == "false"
    for name in (
        "GF_ANALYTICS_REPORTING_ENABLED",
        "GF_ANALYTICS_CHECK_FOR_UPDATES",
        "GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES",
        "GF_NEWS_NEWS_FEED_ENABLED",
    ):
        assert env[name]["value"] == "false", name
    password = env["GF_SECURITY_ADMIN_PASSWORD"]["valueFrom"]["secretKeyRef"]
    assert password == {"name": "bfs-grafana", "key": "admin-password", "optional": False}


def test_dashboards_are_files_and_the_ui_cannot_change_them() -> None:
    provider = yaml.safe_load(
        (OBS / "grafana" / "dashboards" / "dashboards.yml").read_text(encoding="utf-8")
    )["providers"][0]
    assert provider["allowUiUpdates"] is False
    assert provider["disableDeletion"] is True
    dashboard = json.loads(
        (OBS / "grafana" / "dashboards" / "bfs-overview.json").read_text(encoding="utf-8")
    )
    assert dashboard["editable"] is False
    mounts = {m["mountPath"] for m in _containers("grafana.yaml")[0]["volumeMounts"]}
    assert provider["options"]["path"] in mounts


# ---------------------------------------------------------------------------- network


def _policy(name: str) -> dict[str, Any]:
    return next(d for d in _docs("networkpolicy.yaml") if d["metadata"]["name"] == name)


def _ports(rules: list[dict[str, Any]]) -> set[int]:
    return {p["port"] for r in rules for p in r.get("ports", [])}


def test_both_pods_are_closed_in_both_directions_unless_a_rule_opens_it() -> None:
    for name in ("bfs-prometheus", "bfs-grafana"):
        policy = _policy(name)
        assert set(policy["spec"]["policyTypes"]) == {"Ingress", "Egress"}
        selected = policy["spec"]["podSelector"]["matchLabels"]["app.kubernetes.io/name"]
        assert selected == name


def test_prometheus_may_only_be_asked_by_grafana_and_only_scrape_the_service() -> None:
    spec = _policy("bfs-prometheus")["spec"]
    assert len(spec["ingress"]) == 1
    sender = spec["ingress"][0]["from"][0]["podSelector"]["matchLabels"]
    assert sender == {"app.kubernetes.io/name": "bfs-grafana"}
    assert _ports(spec["ingress"]) == {9090}
    assert _ports(spec["egress"]) == {53, 8000, 9100}  # name lookups, the service, the canary


def test_grafana_may_only_reach_prometheus_and_name_lookups() -> None:
    spec = _policy("bfs-grafana")["spec"]
    assert _ports(spec["egress"]) == {53, 9090}
    assert _ports(spec["ingress"]) == {3000}


def test_no_rule_opens_everything() -> None:
    for policy in _docs("networkpolicy.yaml"):
        for rule in policy["spec"].get("egress", []):
            assert "to" in rule, "an egress rule without a destination allows every address"
        text = yaml.safe_dump(policy)
        assert "0.0.0.0/0" not in text
        assert "ipBlock" not in text


# ---------------------------------------------------------------------------- alerts and dashboard


def _alerts() -> list[dict[str, Any]]:
    rules = yaml.safe_load((OBS / "prometheus" / "rules.yml").read_text(encoding="utf-8"))
    return [r for g in rules["groups"] for r in g["rules"]]


def test_every_alert_says_what_why_and_where_to_look_first() -> None:
    alerts = _alerts()
    names = [a["alert"] for a in alerts]
    assert len(names) == len(set(names))
    assert {"BfsDown", "BfsNotReady", "BfsUnverifiedCitations", "BfsSlowAnswers"} <= set(names)
    for alert in alerts:
        assert alert["labels"]["severity"] in {"critical", "warning", "info"}
        for field in ("summary", "why", "first_look"):
            assert alert["annotations"][field].strip(), (alert["alert"], field)
        assert alert["expr"].strip()


def test_every_metric_an_alert_uses_is_one_the_service_exposes() -> None:
    known = _exposed_metric_names()
    for alert in _alerts():
        unknown = _bfs_names(alert["expr"]) - known
        assert not unknown, (alert["alert"], unknown)


def _panels() -> list[dict[str, Any]]:
    dashboard = json.loads(
        (OBS / "grafana" / "dashboards" / "bfs-overview.json").read_text(encoding="utf-8")
    )
    return list(dashboard["panels"])


def test_every_metric_a_panel_uses_is_one_the_service_exposes() -> None:
    known = _exposed_metric_names()
    for panel in _panels():
        for target in panel["targets"]:
            unknown = _bfs_names(target["expr"]) - known
            assert not unknown, (panel["title"], unknown)


def test_dashboard_panels_are_well_formed_and_use_the_one_data_source() -> None:
    panels = _panels()
    ids = [p["id"] for p in panels]
    assert len(ids) == len(set(ids))
    for panel in panels:
        assert panel["datasource"]["uid"] == "bfs-prometheus"
        for target in panel["targets"]:
            assert target["datasource"]["uid"] == "bfs-prometheus"
            assert target["expr"].strip()
    titles = " ".join(p["title"] for p in panels)
    for needed in ("Ready", "Answer time", "outcome", "Tokens per question", "Alerts firing"):
        assert needed in titles


def test_the_latency_panel_draws_the_m3_target_line() -> None:
    panel = next(p for p in _panels() if p["title"].startswith("Answer time"))
    defaults = panel["fieldConfig"]["defaults"]
    assert defaults["custom"]["thresholdsStyle"]["mode"] == "line"
    assert defaults["thresholds"]["steps"][-1]["value"] == 10
