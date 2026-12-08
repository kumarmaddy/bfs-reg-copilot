"""Choosing the model from the environment: the default is kept and mistakes stop the start."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from bfs_reg_copilot.api.__main__ import EXIT_REFUSED, main
from bfs_reg_copilot.api.status import runtime_info
from bfs_reg_copilot.gateway.hosted import HostedGateway, LlmConfigError
from bfs_reg_copilot.gateway.ollama import OllamaGateway
from bfs_reg_copilot.gateway.select import (
    BASE_URL_ENV,
    KEY_ENV,
    MODEL_ENV,
    PROVIDER_ENV,
    REVIEWED_ENV,
    check_config,
    gateway_from_env,
    generator_label,
)

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "deploy" / "helm" / "bfs-reg-copilot"
ALL = (PROVIDER_ENV, BASE_URL_ENV, MODEL_ENV, KEY_ENV, REVIEWED_ENV)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ALL:
        monkeypatch.delenv(name, raising=False)


def _hosted(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> None:
    settings = {
        PROVIDER_ENV: "openai-compatible",
        BASE_URL_ENV: "https://hosted.example/v1",
        MODEL_ENV: "m-1",
        KEY_ENV: "fake-key-0123456789",
        REVIEWED_ENV: "m-1, m-2",
    }
    settings.update(overrides)
    for name, value in settings.items():
        monkeypatch.setenv(name, value)


def test_the_default_is_the_local_model_exactly_as_before() -> None:
    gateway = gateway_from_env("qwen2.5:7b")
    assert isinstance(gateway, OllamaGateway)
    assert gateway.name == "ollama:qwen2.5:7b"
    check_config()
    assert generator_label("qwen2.5:7b") == "qwen2.5:7b"
    assert runtime_info()["generator"] == "qwen2.5:7b"


def test_a_hosted_model_is_chosen_only_when_asked_and_fully_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _hosted(monkeypatch)
    gateway = gateway_from_env("qwen2.5:7b")
    assert isinstance(gateway, HostedGateway)
    assert gateway.name == "hosted:m-1"
    check_config()
    assert runtime_info()["generator"] == "hosted:m-1"


@pytest.mark.parametrize("missing", [BASE_URL_ENV, MODEL_ENV, KEY_ENV, REVIEWED_ENV])
def test_every_hosted_setting_is_required(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    _hosted(monkeypatch)
    monkeypatch.delenv(missing)
    with pytest.raises(LlmConfigError, match=missing):
        check_config()


def test_a_model_off_the_reviewed_list_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _hosted(monkeypatch, **{MODEL_ENV: "m-3"})
    with pytest.raises(LlmConfigError, match="reviewed"):
        check_config()


@pytest.mark.parametrize("value", ["openai", "hosted", "azure", "ollama2"])
def test_a_mistyped_provider_never_falls_back_to_the_local_model(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(PROVIDER_ENV, value)
    with pytest.raises(LlmConfigError, match=PROVIDER_ENV):
        check_config()
    with pytest.raises(LlmConfigError):
        gateway_from_env("qwen2.5:7b")


def test_the_label_never_raises_even_when_the_settings_are_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(PROVIDER_ENV, "openai-compatible")
    assert generator_label("qwen2.5:7b") == "hosted:unconfigured"


def test_the_server_refuses_to_start_on_a_bad_model_setting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _hosted(monkeypatch, **{BASE_URL_ENV: "http://hosted.example/v1"})
    started: list[object] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: started.append(app))
    assert main([]) == EXIT_REFUSED
    assert "https" in capsys.readouterr().out
    assert started == []


def test_the_chart_keeps_the_local_model_by_default_and_the_key_in_a_secret() -> None:
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    assert values["llm"]["provider"] == "ollama"
    assert values["llm"]["apiKey"]["existingSecret"]
    deployment = (CHART / "templates" / "deployment.yaml").read_text(encoding="utf-8")
    assert 'eq .Values.llm.provider "openai-compatible"' in deployment
    for name in (PROVIDER_ENV, BASE_URL_ENV, MODEL_ENV, REVIEWED_ENV, KEY_ENV):
        assert f"name: {name}" in deployment
    key_block = deployment.split(f"name: {KEY_ENV}")[1].split("- name:")[0]
    assert "secretKeyRef" in key_block
    assert "optional: false" in key_block
    assert "required " in deployment, "a hosted model with no address or model must not render"
    assert "llm.provider must be" in deployment, "a mistyped provider must stop the render"


def test_the_hosted_network_rule_exists_only_for_a_hosted_model() -> None:
    policy = (CHART / "templates" / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert 'eq .Values.llm.provider "openai-compatible"' in policy
    assert "port: {{ .Values.networkPolicy.hostedPort }}" in policy
    values = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))
    assert values["networkPolicy"]["hostedPort"] == 443
