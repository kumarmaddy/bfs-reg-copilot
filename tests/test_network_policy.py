"""The network rules, checked as text and YAML. Enforcement is proved on a cluster (docs/25)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "deploy" / "k8s"
CHART = ROOT / "deploy" / "helm" / "bfs-reg-copilot"
TEMPLATE = (CHART / "templates" / "networkpolicy.yaml").read_text(encoding="utf-8")


def _database_policy() -> dict[str, Any]:
    policy: dict[str, Any] = yaml.safe_load(
        (K8S / "postgres-networkpolicy.yaml").read_text(encoding="utf-8")
    )
    return policy


def test_the_database_accepts_only_the_application_on_its_port() -> None:
    spec = _database_policy()["spec"]
    assert spec["policyTypes"] == ["Ingress", "Egress"]
    (rule,) = spec["ingress"]
    (source,) = rule["from"]
    assert source == {"podSelector": {"matchLabels": {"app.kubernetes.io/name": "bfs-reg-copilot"}}}
    assert rule["ports"] == [{"protocol": "TCP", "port": 5432}]


def test_the_database_may_not_start_connections() -> None:
    assert _database_policy()["spec"]["egress"] == []


def test_the_policy_selects_the_database_pods_and_trusts_the_chart_s_pods() -> None:
    selected = _database_policy()["spec"]["podSelector"]["matchLabels"]
    statefulset = yaml.safe_load((K8S / "postgres-statefulset.yaml").read_text(encoding="utf-8"))
    pod_labels = statefulset["spec"]["template"]["metadata"]["labels"]
    assert selected.items() <= pod_labels.items()
    chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))
    allowed = _database_policy()["spec"]["ingress"][0]["from"][0]["podSelector"]["matchLabels"]
    assert allowed["app.kubernetes.io/name"] == chart["name"]


def test_the_app_policy_is_deny_by_default_for_both_directions() -> None:
    assert "{{- if .Values.networkPolicy.enabled }}" in TEMPLATE
    assert "- Ingress" in TEMPLATE
    assert "- Egress" in TEMPLATE
    assert "0.0.0.0/0" not in TEMPLATE
    assert "ipBlock" not in TEMPLATE


def test_the_app_policy_allows_only_names_the_database_and_the_model_port() -> None:
    assert "k8s-app: kube-dns" in TEMPLATE
    assert "port: 5432" in TEMPLATE
    assert "app.kubernetes.io/name: bfs-postgres" in TEMPLATE
    assert "port: {{ .Values.networkPolicy.modelPort }}" in TEMPLATE
    assert "port: 8000" in TEMPLATE
    # One inbound rule and three outbound rules: names, database, model. A fourth, for a hosted
    # model, exists only inside the `llm.provider` condition (slice 4-6).
    assert TEMPLATE.count("\n    - from:") == 1
    assert TEMPLATE.count("\n    - to:") == 2
    assert TEMPLATE.count("\n    - ports:") == 2
    hosted = TEMPLATE.split('{{- if eq .Values.llm.provider "openai-compatible" }}')[1]
    assert hosted.count("\n    - ports:") == 1


def test_the_app_policy_selects_the_same_pods_as_the_deployment() -> None:
    deployment = (CHART / "templates" / "deployment.yaml").read_text(encoding="utf-8")
    assert 'include "bfs.selectorLabels"' in deployment
    assert 'include "bfs.selectorLabels"' in TEMPLATE


def test_the_policy_is_on_by_default_with_the_model_port() -> None:
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    assert values["networkPolicy"]["enabled"] is True
    assert values["networkPolicy"]["modelPort"] == 11434
    assert str(values["ollamaHost"]).endswith(":11434"), "the model port must match ollamaHost"
