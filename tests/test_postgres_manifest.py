"""The in-cluster database manifests, checked as text and YAML: no cluster needed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "deploy" / "k8s"


def _load(name: str) -> dict[str, Any]:
    manifest: dict[str, Any] = yaml.safe_load((K8S / name).read_text(encoding="utf-8"))
    return manifest


def _pod_spec() -> dict[str, Any]:
    spec: dict[str, Any] = _load("postgres-statefulset.yaml")["spec"]["template"]["spec"]
    return spec


def test_the_database_image_matches_docker_compose() -> None:
    image = _pod_spec()["containers"][0]["image"]
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert image in compose, "the cluster must run the same database image as the evidence"
    assert not image.endswith(":latest")


def test_it_is_a_statefulset_with_its_own_disk() -> None:
    manifest = _load("postgres-statefulset.yaml")
    assert manifest["kind"] == "StatefulSet"
    assert manifest["spec"]["replicas"] == 1
    claims = manifest["spec"]["volumeClaimTemplates"]
    assert claims[0]["spec"]["accessModes"] == ["ReadWriteOnce"]


def test_the_password_comes_only_from_a_required_secret() -> None:
    env = {e["name"]: e for e in _pod_spec()["containers"][0]["env"]}
    ref = env["POSTGRES_PASSWORD"]["valueFrom"]["secretKeyRef"]
    assert ref["optional"] is False
    assert "value" not in env["POSTGRES_PASSWORD"]
    for path in K8S.glob("postgres-*.yaml"):
        assert "kind: Secret" not in path.read_text(encoding="utf-8"), path.name


def test_the_pod_is_non_root_and_drops_every_capability() -> None:
    spec = _pod_spec()
    assert spec["securityContext"]["runAsNonRoot"] is True
    assert spec["securityContext"]["runAsUser"] == 999
    assert spec["automountServiceAccountToken"] is False
    container = spec["containers"][0]
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]


def test_the_service_is_internal_only() -> None:
    service = _load("postgres-service.yaml")
    assert service["spec"]["type"] == "ClusterIP"
    assert service["metadata"]["name"] == "bfs-postgres"
    assert service["spec"]["ports"][0]["port"] == 5432
