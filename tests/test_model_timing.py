"""Reading speed and writing speed of the model, from the timings the provider reports."""

from __future__ import annotations

import json
from typing import Any

import httpx
from fastapi.testclient import TestClient

from bfs_reg_copilot.api.app import create_app
from bfs_reg_copilot.api.metrics import Metrics
from bfs_reg_copilot.api.service import AnswerService, Backend
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.ollama import OllamaGateway
from bfs_reg_copilot.gateway.types import Completion, GatewayError, Message, Usage

MESSAGES = [Message("system", "Be brief."), Message("user", "Hello?")]


def _gateway(**extra: Any) -> OllamaGateway:
    def handler(request: httpx.Request) -> httpx.Response:
        body = {
            "message": {"role": "assistant", "content": "hi"},
            "prompt_eval_count": 1000,
            "eval_count": 50,
            "done_reason": "stop",
            **extra,
        }
        return httpx.Response(200, content=json.dumps(body))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OllamaGateway("qwen2.5:7b", host="http://ollama.test", client=client)


def test_ollama_durations_are_read_as_nanoseconds() -> None:
    gateway = _gateway(prompt_eval_duration=2_000_000_000, eval_duration=10_000_000_000)
    completion = gateway.complete(MESSAGES)
    assert completion.prefill_s == 2.0
    assert completion.decode_s == 10.0
    assert gateway.usage.prefill_tokens == 1000
    assert gateway.usage.decode_tokens == 50
    assert gateway.usage.prefill_seconds == 2.0
    assert gateway.usage.decode_seconds == 10.0


def test_a_missing_or_odd_duration_means_not_reported_never_zero() -> None:
    for extra in (
        {},
        {"prompt_eval_duration": None, "eval_duration": "fast"},
        {"prompt_eval_duration": True, "eval_duration": -5},
    ):
        gateway = _gateway(**extra)
        completion = gateway.complete(MESSAGES)
        assert completion.prefill_s is None
        assert completion.decode_s is None
        assert gateway.usage.prefill_tokens == 0
        assert gateway.usage.decode_seconds == 0.0
        assert gateway.usage.calls == 1  # the call itself is still counted


def test_a_call_without_the_split_does_not_dilute_the_speed() -> None:
    usage = Usage()
    usage.add(Completion("a", "m", 1000, 50, "stop", 12.0, prefill_s=2.0, decode_s=10.0))
    usage.add(Completion("b", "m", 4000, 400, "stop", 30.0))  # a provider that did not say
    assert usage.calls == 2
    assert usage.prompt_tokens == 5000
    assert usage.decode_tokens == 50  # only the timed call
    assert usage.decode_seconds == 10.0


def test_the_metrics_show_both_speeds_and_the_totals_they_come_from() -> None:
    metrics = Metrics()
    metrics.record_model_timing(1000, 2.0, 50, 10.0)
    metrics.record_model_timing(1000, 2.0, 50, 10.0)
    text = metrics.render()
    assert "bfs_model_prefill_tokens_total 2000" in text
    assert "bfs_model_prefill_seconds_total 4.000000" in text
    assert "bfs_model_decode_tokens_total 100" in text
    assert "bfs_model_decode_seconds_total 20.000000" in text
    model = metrics.snapshot()["model"]
    assert model["prefill_tokens_per_s"] == 500.0
    assert model["decode_tokens_per_s"] == 5.0


def test_no_timing_yet_gives_no_speed_not_a_division_error() -> None:
    model = Metrics().snapshot()["model"]
    assert model["decode_tokens_per_s"] is None
    assert model["prefill_tokens_per_s"] is None


class _Pipeline:
    def __init__(self, timed: bool) -> None:
        self.usage = Usage()
        self.timed = timed

    def answer(self, question: str) -> PipelineAnswer:
        self.usage.add(
            Completion(
                "ok",
                "m",
                1000,
                50,
                "stop",
                12.0,
                prefill_s=2.0 if self.timed else None,
                decode_s=10.0 if self.timed else None,
            )
        )
        return PipelineAnswer(text="ok", refused=True, cited_chunks=(), retrieved_chunks=())

    def check_ready(self) -> None:
        return None


class _Provenance:
    def lookup(self, chunk_ids: Any) -> dict[str, Any]:
        return {}


def _ask(timed: bool) -> TestClient:
    pipeline = _Pipeline(timed)
    service = AnswerService(lambda: Backend(pipeline, _Provenance(), lambda: None), (GatewayError,))
    client = TestClient(create_app(service, metrics=Metrics()))
    assert client.post("/ask", json={"question": "What is E-23?"}).status_code == 200
    return client


def test_a_question_feeds_the_speed_metrics_through_the_service() -> None:
    client = _ask(timed=True)
    model = client.get("/status").json()["model"]
    assert model["decode_tokens_per_s"] == 5.0
    assert model["prefill_tokens_per_s"] == 500.0
    assert "bfs_model_decode_tokens_total 50" in client.get("/metrics").text


def test_a_provider_that_reports_no_split_leaves_the_speeds_empty() -> None:
    client = _ask(timed=False)
    model = client.get("/status").json()["model"]
    assert model["decode_tokens_per_s"] is None
    assert model["calls"] == 1
    assert model["completion_tokens"] == 50
