"""The hosted-model adapter, tested against a fake hosted server on this machine.

The fake is a real HTTP server on 127.0.0.1 that records what it receives and replies from a
script, so the real HTTP stack, headers and JSON are exercised. No hosted model is called, no key is
real, and nothing leaves the machine.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest

from bfs_reg_copilot.gateway.hosted import HostedGateway, LlmConfigError, check_base_url
from bfs_reg_copilot.gateway.types import GatewayError, Message

MODEL = "fake-model-2026-12"
KEY = "fake-key-0123456789abcdef"
SCHEMA = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}
MESSAGES = [Message("system", "Be brief."), Message("user", "What is a model inventory?")]
GOOD = {
    "choices": [{"message": {"content": '{"x":"ok"}'}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 21, "completion_tokens": 5},
}


@dataclass
class Fake:
    port: int
    replies: list[tuple[int, dict[str, Any], dict[str, str]]] = field(default_factory=list)
    seen: list[dict[str, Any]] = field(default_factory=list)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def reply(
        self, status: int, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None
    ) -> None:
        self.replies.append((status, body if body is not None else GOOD, headers or {}))


def _serve(fake_box: list[Fake]) -> tuple[ThreadingHTTPServer, Fake]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            fake = fake_box[0]
            length = int(self.headers.get("content-length", 0))
            fake.seen.append(
                {
                    "path": self.path,
                    "auth": self.headers.get("authorization"),
                    "body": json.loads(self.rfile.read(length) or b"{}"),
                }
            )
            status, body, headers = fake.replies.pop(0) if fake.replies else (200, GOOD, {})
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake = Fake(server.server_address[1])
    fake_box.append(fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, fake


@pytest.fixture
def fake() -> Iterator[Fake]:
    server, handle = _serve([])
    yield handle
    server.shutdown()
    server.server_close()


def _gateway(fake: Fake, **kwargs: Any) -> HostedGateway:
    return HostedGateway(
        MODEL,
        base_url=fake.url,
        api_key=KEY,
        reviewed_models=[MODEL],
        sleep=lambda _s: None,
        **kwargs,
    )


# --------------------------------------------------------------------------- what is sent


def test_the_request_has_the_expected_shape(fake: Fake) -> None:
    _gateway(fake).complete(MESSAGES, schema=SCHEMA, max_tokens=64)
    (seen,) = fake.seen
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    body = seen["body"]
    assert body["model"] == MODEL
    assert body["temperature"] == 0.0
    assert body["max_tokens"] == 64
    assert body["stream"] is False
    assert isinstance(body["seed"], int)
    assert body["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "What is a model inventory?"},
    ]
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "answer", "strict": True, "schema": SCHEMA},
    }


def test_without_a_schema_no_format_is_requested(fake: Fake) -> None:
    _gateway(fake).complete(MESSAGES)
    assert "response_format" not in fake.seen[0]["body"]


# --------------------------------------------------------------------------- what is read


def test_the_reply_is_read_and_counted(fake: Fake) -> None:
    gateway = _gateway(fake)
    completion = gateway.complete(MESSAGES, schema=SCHEMA)
    assert completion.text == '{"x":"ok"}'
    assert completion.model == MODEL
    assert (completion.prompt_tokens, completion.completion_tokens) == (21, 5)
    assert completion.finish_reason == "stop"
    gateway.complete(MESSAGES)
    assert (gateway.usage.calls, gateway.usage.prompt_tokens) == (2, 42)


def test_a_cut_off_reply_says_so(fake: Fake) -> None:
    fake.reply(200, {"choices": [{"message": {"content": "{"}, "finish_reason": "length"}]})
    assert _gateway(fake).complete(MESSAGES).finish_reason == "length"


def test_an_empty_reply_is_unusable_text_not_a_crash(fake: Fake) -> None:
    fake.reply(
        200, {"choices": [{"message": {"content": None}, "finish_reason": "content_filter"}]}
    )
    completion = _gateway(fake).complete(MESSAGES)
    assert completion.text == ""
    assert completion.finish_reason == "content_filter"


@pytest.mark.parametrize(
    "body",
    [{}, {"choices": []}, {"choices": [{}]}, {"choices": [{"message": {"content": 5}}]}],
)
def test_a_reply_of_the_wrong_shape_is_an_error(fake: Fake, body: dict[str, Any]) -> None:
    fake.reply(200, body)
    with pytest.raises(GatewayError, match="shape"):
        _gateway(fake).complete(MESSAGES)


# --------------------------------------------------------------------------- failures


def test_a_server_error_is_retried_then_succeeds(fake: Fake) -> None:
    fake.reply(503, {"error": "busy"})
    fake.reply(200)
    assert _gateway(fake).complete(MESSAGES).text == '{"x":"ok"}'
    assert len(fake.seen) == 2


def test_it_gives_up_after_the_retries_without_echoing_the_reply(fake: Fake) -> None:
    for _ in range(3):
        fake.reply(500, {"error": "the prompt was: What is a model inventory?"})
    with pytest.raises(GatewayError) as caught:
        _gateway(fake).complete(MESSAGES)
    assert len(fake.seen) == 3
    assert "HTTP 500" in str(caught.value)
    assert "prompt was" not in str(caught.value)


def test_a_rate_limit_reply_waits_as_told_then_retries(fake: Fake) -> None:
    waits: list[float] = []
    fake.reply(429, {"error": "slow down"}, {"retry-after": "7"})
    fake.reply(200)
    gateway = HostedGateway(
        MODEL, base_url=fake.url, api_key=KEY, reviewed_models=[MODEL], sleep=waits.append
    )
    gateway.complete(MESSAGES)
    assert waits == [7.0]


def test_a_client_error_is_not_retried_and_not_echoed(fake: Fake) -> None:
    fake.reply(401, {"error": {"message": f"bad key {KEY}"}})
    with pytest.raises(GatewayError) as caught:
        _gateway(fake).complete(MESSAGES)
    assert len(fake.seen) == 1
    assert "401" in str(caught.value)
    assert KEY not in str(caught.value)


def test_a_dead_server_is_reported_by_type_only() -> None:
    gateway = HostedGateway(
        MODEL,
        base_url="http://127.0.0.1:9/v1",
        api_key=KEY,
        reviewed_models=[MODEL],
        retries=1,
        sleep=lambda _s: None,
    )
    with pytest.raises(GatewayError) as caught:
        gateway.complete(MESSAGES)
    assert "2 tries" in str(caught.value)
    assert KEY not in str(caught.value)


def test_a_redirect_is_not_followed_so_the_key_stays_put(fake: Fake) -> None:
    server, other = _serve([])
    try:
        fake.reply(302, {}, {"location": f"{other.url}/chat/completions"})
        with pytest.raises(GatewayError, match="HTTP 302"):
            _gateway(fake).complete(MESSAGES)
        assert other.seen == []
    finally:
        server.shutdown()
        server.server_close()


def test_a_prompt_that_cannot_fit_is_refused_before_anything_is_sent(fake: Fake) -> None:
    with pytest.raises(GatewayError, match="too long"):
        _gateway(fake, num_ctx=100).complete([Message("user", "x" * 5000)])
    assert fake.seen == []


def test_a_reply_that_is_not_json_is_an_error(fake: Fake) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="<html>"))
    gateway = HostedGateway(
        MODEL,
        base_url="https://hosted.example/v1",
        api_key=KEY,
        reviewed_models=[MODEL],
        client=httpx.Client(transport=transport),
    )
    with pytest.raises(GatewayError, match="not JSON"):
        gateway.complete(MESSAGES)


# --------------------------------------------------------------------------- refusing to start


def test_an_unreviewed_model_is_refused() -> None:
    with pytest.raises(LlmConfigError, match="reviewed"):
        HostedGateway(
            "other", base_url="https://h.example/v1", api_key=KEY, reviewed_models=[MODEL]
        )
    with pytest.raises(LlmConfigError, match="reviewed"):
        HostedGateway("", base_url="https://h.example/v1", api_key=KEY, reviewed_models=[""])


@pytest.mark.parametrize("key", ["", "has space", "line\nbreak", "tab\there"])
def test_a_missing_or_unsafe_key_is_refused(key: str) -> None:
    with pytest.raises(LlmConfigError, match="key"):
        HostedGateway(MODEL, base_url="https://h.example/v1", api_key=key, reviewed_models=[MODEL])


@pytest.mark.parametrize(
    "url",
    [
        "http://hosted.example/v1",
        "ftp://hosted.example/v1",
        "https://user:pass@hosted.example/v1",
        "https://hosted.example/v1?api_key=abc",
        "https://hosted.example/v1#frag",
        "https:///v1",
        "not a url",
    ],
)
def test_an_unsafe_address_is_refused(url: str) -> None:
    with pytest.raises(LlmConfigError):
        check_base_url(url)


def test_https_and_this_machine_are_accepted() -> None:
    assert check_base_url("https://hosted.example/v1/") == "https://hosted.example/v1"
    assert check_base_url("http://127.0.0.1:8080/v1") == "http://127.0.0.1:8080/v1"
    assert check_base_url("http://localhost:8080/v1") == "http://localhost:8080/v1"
    with pytest.raises(LlmConfigError):
        check_base_url("http://10.0.0.5/v1")


# --------------------------------------------------------------------------- what is recorded


def test_the_key_is_never_in_what_is_recorded(fake: Fake) -> None:
    gateway = _gateway(fake)
    shown = json.dumps(gateway.describe()) + gateway.name + repr(gateway.usage)
    assert KEY not in shown
    settings = gateway.describe()
    assert settings["provider"] == "openai-compatible"
    assert settings["model"] == MODEL
    assert settings["endpoint_host"] == f"127.0.0.1:{fake.port}"
    assert "hosted endpoint" in settings["model_digest"]


def test_readiness_makes_no_call_so_a_probe_costs_nothing(fake: Fake) -> None:
    _gateway(fake).check_ready()
    assert fake.seen == []
