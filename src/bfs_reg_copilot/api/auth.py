"""Access key for the HTTP layer.

One shared key, sent as `Authorization: Bearer <key>`. It is a gate against casual and automated
misuse, not a user system: it says "this caller was given the key", not who they are. Real user
identity (single sign-on) belongs in front of this service, in the gateway or ingress.

The key is a long random token, not a password a person chose, so it is compared as it is: there is
nothing to hash and nothing to slow down. The comparison is constant-time over a fixed width, and
the length is checked without an early exit, so a caller learns neither where the first wrong
character is nor how long the key is. The key is never logged and never returned.
"""

from __future__ import annotations

import hmac
import os
from typing import Final

KEY_ENV: Final = "BFS_API_KEY"
MIN_KEY_CHARS: Final = 24
MAX_KEY_CHARS: Final = 200
_WIDTH: Final = 256  # both sides are padded to this before comparing; larger than any valid key


class WeakKeyError(ValueError):
    """The configured key is too short to be a real secret, or too long to be a real key."""


def key_from_env() -> str | None:
    value = os.environ.get(KEY_ENV, "").strip()
    return value or None


def _fixed_width(value: bytes) -> bytes:
    return value[:_WIDTH].ljust(_WIDTH, b"\0")


class KeyChecker:
    def __init__(self, key: str) -> None:
        if not MIN_KEY_CHARS <= len(key) <= MAX_KEY_CHARS:
            raise WeakKeyError(
                f"{KEY_ENV} must be at least {MIN_KEY_CHARS} and at most {MAX_KEY_CHARS} "
                "characters long."
            )
        self._key = key.encode("utf-8")
        self._padded = _fixed_width(self._key)

    def accepts(self, authorization: str | None) -> bool:
        """True only for a header of the form `Bearer <the key>`."""
        if not authorization:
            return False
        scheme, _, supplied = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied.strip():
            return False
        candidate = supplied.strip().encode("utf-8")
        same_content = hmac.compare_digest(_fixed_width(candidate), self._padded)
        same_length = len(candidate) == len(self._key)
        return same_content and same_length
