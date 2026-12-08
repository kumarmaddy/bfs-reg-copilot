"""Per-client rate limit for /ask: a token bucket held in memory.

Each client has a bucket that holds up to `burst` tokens and refills at `per_minute` tokens a
minute. A question costs one token. An empty bucket means "try again in N seconds", answered at
once, with no model call. This protects model time (one question takes about 20 seconds), not just
the network.

Limits to know about: the buckets live in this process, so with several replicas each one counts
separately; and a client is its network address, so callers behind one shared proxy share a bucket
until the proxy's forwarded address is trusted (a deployment step, not done here). A distributed
limit belongs in the gateway.
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Final

SWITCH_ENV: Final = "BFS_RATE_LIMIT"  # "off" disables the limit (load tests, local work)
BURST_ENV: Final = "BFS_RATE_BURST"
PER_MINUTE_ENV: Final = "BFS_RATE_PER_MINUTE"
DEFAULT_BURST: Final = 3
DEFAULT_PER_MINUTE: Final = 2.0
MAX_CLIENTS: Final = 10_000  # bounds memory: the least recently seen client is forgotten first


class RateConfigError(ValueError):
    """A rate-limit setting is not usable."""


class TokenBuckets:
    def __init__(
        self,
        burst: int,
        per_minute: float,
        clock: Callable[[], float] = time.monotonic,
        max_clients: int = MAX_CLIENTS,
    ) -> None:
        if burst < 1:
            raise RateConfigError("The burst must be at least 1.")
        if per_minute <= 0:
            raise RateConfigError("The refill rate must be above 0 per minute.")
        self.burst = burst
        self.per_minute = per_minute
        self._rate = per_minute / 60.0
        self._clock = clock
        self._max_clients = max_clients
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()

    def take(self, client: str) -> int:
        """0 if a token was taken (the request may go on); else whole seconds until one is free."""
        now = self._clock()
        with self._lock:
            tokens, stamp = self._buckets.pop(client, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - stamp) * self._rate)
            wait = 0
            if tokens >= 1.0:
                tokens -= 1.0
            else:
                wait = max(1, math.ceil((1.0 - tokens) / self._rate))
            self._buckets[client] = (tokens, now)
            while len(self._buckets) > self._max_clients:
                self._buckets.popitem(last=False)
            return wait

    @property
    def clients(self) -> int:
        with self._lock:
            return len(self._buckets)


def _read(name: str, default: float, kind: type[int] | type[float]) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return kind(raw)
    except ValueError:
        raise RateConfigError(f"{name} must be a number, not {raw!r}.") from None


def limiter_from_env() -> TokenBuckets | None:
    """The limiter the server runs with. On by default; BFS_RATE_LIMIT=off turns it off."""
    if os.environ.get(SWITCH_ENV, "").strip().lower() == "off":
        return None
    burst = int(_read(BURST_ENV, DEFAULT_BURST, int))
    per_minute = float(_read(PER_MINUTE_ENV, DEFAULT_PER_MINUTE, float))
    return TokenBuckets(burst, per_minute)
