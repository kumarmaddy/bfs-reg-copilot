"""The Helm chart's safety settings, checked as text: no cluster and no helm needed."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "deploy" / "helm" / "bfs-reg-copilot"
TEMPLATES = CHART / "templates"


def _text(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def test_chart_and_values_are_valid_yaml_with_safe_defaults() -> None:
    chart = yaml.safe_load((CHART / "Chart.yaml").read_text(encoding="utf-8"))
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    assert chart["apiVersion"] == "v2"
    assert chart["name"] == "bfs-reg-copilot"
    assert values["image"]["tag"] not in ("", "latest")
    assert values["image"]["pullPolicy"] == "IfNotPresent"
    assert values["resources"]["requests"]["memory"]
    assert values["resources"]["limits"]["memory"]
    assert values["guard"] == "1"
    assert values["database"]["existingSecret"]


def test_the_pod_is_non_root_read_only_and_drops_every_capability() -> None:
    deployment = _text("deployment.yaml")
    for setting in (
        "runAsNonRoot: true",
        "runAsUser: 10001",
        "allowPrivilegeEscalation: false",
        "readOnlyRootFilesystem: true",
        "type: RuntimeDefault",
        "- ALL",
    ):
        assert setting in deployment, setting
    assert "privileged" not in deployment
    assert "hostNetwork" not in deployment


def test_the_uid_matches_the_image() -> None:
    assert "10001" in (ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_probes_use_the_right_endpoints() -> None:
    deployment = _text("deployment.yaml")
    for probe, path in (
        ("startupProbe", "/health"),
        ("livenessProbe", "/health"),
        ("readinessProbe", "/ready"),
    ):
        block = deployment.split(probe + ":")[1].split("Probe:")[0]
        assert f"path: {path}" in block, probe


def test_the_database_url_comes_only_from_a_required_secret() -> None:
    deployment = _text("deployment.yaml")
    block = deployment.split("name: BFS_DATABASE_URL")[1].split("startupProbe")[0]
    assert "secretKeyRef" in block
    assert "optional: false" in block
    for path in TEMPLATES.glob("*"):
        assert "kind: Secret" not in path.read_text(encoding="utf-8"), "the chart holds no secrets"
    assert "postgresql://" not in (CHART / "values.yaml").read_text(encoding="utf-8")


def test_the_service_account_token_is_not_mounted() -> None:
    assert "automountServiceAccountToken: false" in _text("deployment.yaml")
    assert "automountServiceAccountToken: false" in _text("serviceaccount.yaml")


def test_no_floating_image_tag_anywhere() -> None:
    for path in [*TEMPLATES.glob("*"), CHART / "values.yaml"]:
        assert ":latest" not in path.read_text(encoding="utf-8"), path.name
