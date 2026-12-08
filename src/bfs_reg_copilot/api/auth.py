"""Access key for the HTTP layer.

One shared key, sent as `Authorization: Bearer <key>`. It is a gate against casual and automated
misuse, not a user system: it says "this caller was given the key", not who they are. Real user
identity (single sign-on) belongs in front of this service, in the gateway or ingress.

The key is never logged and never returned. Comparison is constant-time and does not leak the
key's length: both sides are hashed to a fixed size first.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Final

KEY_ENV: Final = "BFS_API_KEY"
MIN_KEY_CHARS: Final = 24
KDF_HASH_NAME: Final = "sha256"
KDF_ITERATIONS: Final = 600_000
KDF_SALT: Final = b"bfs_reg_copilot:api-key:v1"
KDF_DKLEN: Final = 32


class WeakKeyError(ValueError):
    """The configured key is too short to be a real secret."""


def key_from_env() -> str | None:
    value = os.environ.get(KEY_ENV, "").strip()
    return value or None


class KeyChecker:
    def __init__(self, key: str) -> None:
        if len(key) < MIN_KEY_CHARS:
            raise WeakKeyError(f"{KEY_ENV} must be at least {MIN_KEY_CHARS} characters long.")
        self._digest = hashlib.pbkdf2_hmac(
            KDF_HASH_NAME, key.encode("utf-8"), KDF_SALT, KDF_ITERATIONS, dklen=KDF_DKLEN
        )

    def accepts(self, authorization: str | None) -> bool:
        """True only for a header of the form `Bearer <the key>`."""
        if not authorization:
            return False
        scheme, _, supplied = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied.strip():
            return False
        candidate = hashlib.pbkdf2_hmac(
            KDF_HASH_NAME,
            supplied.strip().encode("utf-8"),
            KDF_SALT,
            KDF_ITERATIONS,
            dklen=KDF_DKLEN,
        )
        return hmac.compare_digest(candidate, self._digest)
