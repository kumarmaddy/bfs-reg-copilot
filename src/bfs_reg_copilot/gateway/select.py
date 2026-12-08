"""Which model answers questions: chosen once, from the environment, and never by accident.

BFS_LLM_PROVIDER is "ollama" (the default: the local model every earlier result was measured on)
or "openai-compatible" (a hosted model). A hosted model needs all four of BFS_LLM_BASE_URL,
BFS_LLM_MODEL, BFS_LLM_API_KEY and BFS_LLM_REVIEWED_MODELS (comma separated: the models whose
licence and model-risk review exist). A mistyped provider name is an error, never a quiet
fall-back to the local model, because the two are not the same evidence (docs/25, F-2).
"""

from __future__ import annotations

import os
from typing import Final

import httpx

from bfs_reg_copilot.gateway.hosted import PROVIDER_NAME, HostedGateway, LlmConfigError
from bfs_reg_copilot.gateway.ollama import OllamaGateway
from bfs_reg_copilot.gateway.types import LLMGateway

PROVIDER_ENV: Final = "BFS_LLM_PROVIDER"
BASE_URL_ENV: Final = "BFS_LLM_BASE_URL"
MODEL_ENV: Final = "BFS_LLM_MODEL"
KEY_ENV: Final = "BFS_LLM_API_KEY"
REVIEWED_ENV: Final = "BFS_LLM_REVIEWED_MODELS"
LOCAL: Final = "ollama"
PROVIDERS: Final = (LOCAL, PROVIDER_NAME)


def provider() -> str:
    raw = os.environ.get(PROVIDER_ENV, "").strip().lower() or LOCAL
    if raw not in PROVIDERS:
        raise LlmConfigError(f"{PROVIDER_ENV} must be one of {PROVIDERS}, not {raw!r}")
    return raw


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise LlmConfigError(f"{name} is required for a hosted model")
    return value


def _hosted(client: httpx.Client | None) -> HostedGateway:
    reviewed = [m.strip() for m in os.environ.get(REVIEWED_ENV, "").split(",") if m.strip()]
    if not reviewed:
        raise LlmConfigError(f"{REVIEWED_ENV} is required for a hosted model")
    return HostedGateway(
        _required(MODEL_ENV),
        base_url=_required(BASE_URL_ENV),
        api_key=_required(KEY_ENV),
        reviewed_models=reviewed,
        client=client,
    )


def gateway_from_env(
    model: str, think: bool | None = None, client: httpx.Client | None = None
) -> LLMGateway:
    """The gateway the pipeline calls. `model` and `think` apply to the local model only."""
    if provider() == LOCAL:
        return OllamaGateway(model, think=think)
    return _hosted(client)


def check_config() -> None:
    """Raise LlmConfigError if the settings cannot start a gateway. Makes no network call."""
    if provider() != LOCAL:
        _hosted(None)


def generator_label(local_model: str) -> str:
    """What /status and /metrics say is answering. Never raises: it only reads names."""
    if os.environ.get(PROVIDER_ENV, "").strip().lower() == PROVIDER_NAME:
        return f"hosted:{os.environ.get(MODEL_ENV, '').strip() or 'unconfigured'}"
    return local_model
