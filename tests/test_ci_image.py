"""The image's build, scan and pinning rules, checked as text and YAML: no Docker needed here.

The checks stop a later edit from quietly undoing a supply-chain control. They do not run the scan:
that happens in CI (and, before a push, by hand: docs/25 section 21).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
DIGEST = r"sha256:[0-9a-f]{64}"


def _image_job() -> dict[str, Any]:
    job: dict[str, Any] = CI["jobs"]["image"]
    return job


def _run_text() -> str:
    return "\n".join(str(s.get("run", "")) for s in _image_job()["steps"])


def test_the_base_images_and_the_frontend_are_pinned_by_digest() -> None:
    lines = DOCKERFILE.splitlines()
    assert re.fullmatch(rf"# syntax=docker/dockerfile:1@{DIGEST}", lines[0])
    froms = [line for line in lines if line.startswith("FROM ")]
    assert len(froms) == 2
    for line in froms:
        assert re.fullmatch(rf"FROM python:3\.12-slim@{DIGEST} AS (build|runtime)", line), line
    assert "${PYTHON_VERSION}" not in DOCKERFILE, "a tag variable beside a digest is a silent trap"


def test_the_installer_version_is_given_by_the_build_not_defaulted() -> None:
    assert "ARG UV_VERSION\n" in DOCKERFILE
    assert re.search(
        r'UV_VERSION: "\d+\.\d+\.\d+"', (ROOT / ".github/workflows/ci.yml").read_text()
    )
    assert '--build-arg UV_VERSION="$UV_VERSION"' in _run_text()


def test_the_image_job_builds_checks_scans_and_records_but_never_pushes() -> None:
    text = _run_text()
    assert "docker build" in text
    assert "docker push" not in text
    assert "login" not in text.lower()
    assert "--exit-code 1" in text
    assert "--severity HIGH,CRITICAL" in text
    assert "--ignore-unfixed" in text
    assert "--format cyclonedx" in text
    assert "--input /work/image.tar" in text


def test_the_scanner_is_a_digest_pinned_container_not_a_third_party_action() -> None:
    job = _image_job()
    assert re.fullmatch(
        rf"ghcr\.io/aquasecurity/trivy:0\.69\.\d+@{DIGEST}", job["env"]["TRIVY_IMAGE"]
    )
    for step in job["steps"]:
        used = str(step.get("uses", ""))
        assert not used or used.startswith("actions/"), (
            f"third-party action in the image job: {used}"
        )
    assert "aquasecurity/trivy-action" not in (ROOT / ".github/workflows/ci.yml").read_text()


def test_the_scanner_never_gets_the_docker_socket() -> None:
    assert "docker.sock" not in _run_text()


def test_the_container_is_smoke_tested_for_the_controls_that_matter() -> None:
    text = _run_text()
    assert "if docker run --rm bfs-reg-copilot:ci" in text, "must refuse to start without a key"
    assert "/health" in text
    assert '= "401"' in text, "an unauthenticated /status must be refused"
    assert '= "10001"' in text, "the container must not run as root"


def test_workflow_permissions_stay_read_only() -> None:
    assert CI["permissions"] == {"contents": "read"}
    assert "permissions" not in _image_job()


def test_dependabot_watches_the_dockerfile_and_the_actions() -> None:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    ecosystems = {u["package-ecosystem"] for u in config["updates"]}
    assert {"pip", "github-actions", "docker"} <= ecosystems


def test_every_scan_exception_has_a_reason_and_a_near_expiry() -> None:
    lines = (ROOT / "ci" / "trivyignore").read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines):
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(
            r"(CVE-\d{4}-\d{4,}|GHSA-[\w-]+|DS-?\d+|AVD-[\w-]+) exp:(\d{4}-\d{2}-\d{2})", line
        )
        assert match, f"line {number + 1}: use `<ID> exp:YYYY-MM-DD`"
        assert number > 0, f"line {number + 1}: say why, above"
        assert lines[number - 1].startswith("# "), f"line {number + 1}: say why, above"
        expires = date.fromisoformat(match.group(2))
        assert expires <= date.today() + timedelta(days=90), f"line {number + 1}: too far away"


def test_the_chart_can_run_an_image_by_digest_and_still_defaults_to_the_local_tag() -> None:
    chart = ROOT / "deploy" / "helm" / "bfs-reg-copilot"
    values = yaml.safe_load((chart / "values.yaml").read_text(encoding="utf-8"))
    assert values["image"]["digest"] == ""
    assert values["image"]["tag"] not in ("", "latest")
    deployment = (chart / "templates" / "deployment.yaml").read_text(encoding="utf-8")
    assert "{{- if .Values.image.digest }}" in deployment
    assert 'printf "%s@%s" .Values.image.repository .Values.image.digest' in deployment
    assert 'required "image.tag is required"' in deployment


def test_dependabot_may_re_pin_the_python_image_but_not_change_its_version() -> None:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    (docker,) = [u for u in config["updates"] if u["package-ecosystem"] == "docker"]
    rules = [r for r in docker.get("ignore", []) if r["dependency-name"] == "python"]
    assert rules, "a language-version bump must be a deliberate slice, not a bot pull request"
    ignored = set(rules[0]["update-types"])
    assert {"version-update:semver-major", "version-update:semver-minor"} <= ignored
