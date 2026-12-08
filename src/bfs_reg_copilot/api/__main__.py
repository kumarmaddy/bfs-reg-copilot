"""Run the API: `uv run python -m bfs_reg_copilot.api`. Local only unless told otherwise."""

from __future__ import annotations

import argparse
import ipaddress
import logging
import sys

from bfs_reg_copilot.api.app import create_app
from bfs_reg_copilot.api.auth import KEY_ENV, KeyChecker, WeakKeyError, key_from_env
from bfs_reg_copilot.api.backend import DEPENDENCY_ERRORS, DEPENDENCY_NAMES, build_backend
from bfs_reg_copilot.api.ratelimit import RateConfigError, limiter_from_env
from bfs_reg_copilot.api.service import AnswerService
from bfs_reg_copilot.api.status import runtime_info
from bfs_reg_copilot.gateway.hosted import LlmConfigError
from bfs_reg_copilot.gateway.select import check_config

EXIT_OK = 0
EXIT_REFUSED = 2


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bfs_reg_copilot.api", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help=f"allow a non-local address. Requires {KEY_ENV} (at least 24 characters) to be set.",
    )
    args = parser.parse_args(argv)
    key = key_from_env()
    if key is not None:
        try:
            KeyChecker(key)
        except WeakKeyError as exc:
            print(f"refusing to start: {exc}")
            return EXIT_REFUSED
    if not is_loopback(args.host):
        if not args.allow_remote:
            print(
                f"refusing to listen on {args.host}: without {KEY_ENV} the API has no "
                f"authentication. Use 127.0.0.1, or pass --allow-remote and set {KEY_ENV}."
            )
            return EXIT_REFUSED
        if key is None:
            print(
                f"refusing to listen on {args.host}: {KEY_ENV} is not set, so the API would "
                "have no authentication."
            )
            return EXIT_REFUSED
    try:
        limiter = limiter_from_env()
    except RateConfigError as exc:
        print(f"refusing to start: {exc}")
        return EXIT_REFUSED
    try:
        check_config()
    except LlmConfigError as exc:
        print(f"refusing to start: {exc}")
        return EXIT_REFUSED
    import uvicorn  # imported late so `--help` and the host check work without the server

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    service = AnswerService(build_backend, DEPENDENCY_ERRORS, dependency_names=DEPENDENCY_NAMES)
    app = create_app(service, runtime_info(), api_key=key, rate_limiter=limiter)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
