"""Gateway to a hosted model that speaks the common OpenAI-style chat API.

It sends one request, POST {base_url}/chat/completions, and reads the reply. The choices below are
the ones a bank's reviewer will ask about:
- only a model named on the reviewed list can be called (an unreviewed model is refused at start);
- the address must be https (plain http only for this machine, for tests), with no credentials or
  query in the URL, and a redirect is never followed, so the key cannot be handed to another host;
- the key is held in memory only: it is never logged, never in describe(), never in an error;
- decoding is as repeatable as the provider allows: temperature 0 and a fixed seed;
- failures are retried a bounded number of times, then reported without echoing the reply;
- readiness makes no call (a provider call on every probe would cost money and send data), so a
  provider outage shows up as a failed question and in the canary (slice 4-8), not in /ready.

What leaves the machine on every call: the question and the retrieved passages. See ADR-0022.
"""

from __future__ import annotations

import ipaddress
import time
from collections.abc import Callable, Collection
from typing import Any, Final
from urllib.parse import urlsplit

import httpx

from bfs_reg_copilot.gateway.ollama import DEFAULT_NUM_CTX, DEFAULT_SEED, estimate_tokens
from bfs_reg_copilot.gateway.types import Completion, GatewayError, Message, Usage

PROVIDER_NAME: Final = "openai-compatible"
MAX_BACKOFF_S: Final = 30.0


class LlmConfigError(GatewayError):
    """A hosted-model setting is missing or not acceptable. Raised before anything is sent."""


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_base_url(base_url: str) -> str:
    """The address with no trailing slash, or LlmConfigError."""
    parts = urlsplit(base_url.strip())
    if not parts.hostname:
        raise LlmConfigError("the hosted model address has no host name")
    if parts.username or parts.password:
        raise LlmConfigError("the hosted model address must not contain credentials")
    if parts.query or parts.fragment:
        raise LlmConfigError("the hosted model address must not contain a query or fragment")
    if parts.scheme != "https" and not (parts.scheme == "http" and _is_loopback(parts.hostname)):
        raise LlmConfigError("the hosted model address must be https (http only for this machine)")
    return base_url.strip().rstrip("/")


class HostedGateway:
    is_test_double = False

    def __init__(
        self,
        model: str,
        *,
        base_url: str,
        api_key: str,
        reviewed_models: Collection[str],
        client: httpx.Client | None = None,
        num_ctx: int = DEFAULT_NUM_CTX,
        seed: int = DEFAULT_SEED,
        temperature: float = 0.0,
        timeout_s: float = 120.0,
        retries: int = 2,
        strict_schema: bool = True,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not model or model not in reviewed_models:
            raise LlmConfigError(f"model {model!r} is not on the reviewed list for hosted use")
        if not api_key or any(c.isspace() or ord(c) < 32 for c in api_key):
            raise LlmConfigError("the hosted model key is missing or contains white space")
        self._base = check_base_url(base_url)
        self._host = urlsplit(self._base).netloc
        self.model = model
        self.name = f"hosted:{model}"
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        # follow_redirects is off on purpose: a redirect must not carry the key to another host.
        self._client = client or httpx.Client(timeout=timeout_s, follow_redirects=False)
        self._num_ctx = num_ctx
        self._seed = seed
        self._temperature = temperature
        self._strict = strict_schema
        self._retries = retries
        self._sleep = sleep
        self.usage = Usage()

    def describe(self) -> dict[str, str]:
        return {
            "provider": PROVIDER_NAME,
            "model": self.model,
            "endpoint_host": self._host,
            # A hosted model can change under the same name; pin a dated model name where offered.
            "model_digest": "not available from a hosted endpoint",
            "temperature": str(self._temperature),
            "seed": str(self._seed),
            "num_ctx": str(self._num_ctx),
        }

    def check_ready(self) -> None:
        """Nothing to call: the settings were checked at construction, and a probe must not cost."""
        return None

    def complete(
        self,
        messages: list[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 512,
    ) -> Completion:
        needed = sum(estimate_tokens(m.content) for m in messages) + max_tokens
        if needed > self._num_ctx:
            raise GatewayError(
                f"prompt too long: about {needed} tokens needed, window is {self._num_ctx}"
            )
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": self._temperature,
            "seed": self._seed,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": self._strict, "schema": schema},
            }
        started = time.perf_counter()
        body = self._post(payload)
        choices = body.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
            raise GatewayError("unexpected reply shape from the hosted model")
        message: dict[str, Any] = choice["message"]
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise GatewayError("unexpected reply shape from the hosted model")
        usage = body.get("usage")
        counts = usage if isinstance(usage, dict) else {}
        completion = Completion(
            text=content or "",  # an empty reply is unusable output; the pipeline fails closed
            model=self.model,
            prompt_tokens=int(counts.get("prompt_tokens", 0)),
            completion_tokens=int(counts.get("completion_tokens", 0)),
            finish_reason=str(choice.get("finish_reason") or "stop"),
            latency_s=time.perf_counter() - started,
        )
        self.usage.add(completion)
        return completion

    def _delay(self, attempt: int, response: httpx.Response | None) -> float:
        if response is not None:
            try:
                return min(float(response.headers["retry-after"]), MAX_BACKOFF_S)
            except (KeyError, ValueError):
                pass
        return float(min(2.0**attempt, MAX_BACKOFF_S))

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        last = "no attempt made"
        wait_for: httpx.Response | None = None
        for attempt in range(self._retries + 1):
            if attempt:
                self._sleep(self._delay(attempt, wait_for))
            wait_for = None
            try:
                response = self._client.post(
                    f"{self._base}/chat/completions", json=payload, headers=self._headers
                )
            except httpx.TransportError as exc:
                last = type(exc).__name__  # the message can name the address; the type is enough
                continue
            if response.status_code == 429 or response.status_code >= 500:
                last = f"HTTP {response.status_code}"
                wait_for = response
                continue
            if response.status_code >= 300:  # a redirect or a 4xx will not improve by waiting
                raise GatewayError(
                    f"the hosted model refused the request: HTTP {response.status_code}"
                )
            try:
                body = response.json()
            except ValueError:
                raise GatewayError("the hosted model reply was not JSON") from None
            if not isinstance(body, dict):
                raise GatewayError("the hosted model reply was not a JSON object")
            return body
        raise GatewayError(
            f"hosted model unreachable or failing after {self._retries + 1} tries: {last}"
        )
