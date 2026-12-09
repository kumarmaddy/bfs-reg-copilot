"""The HTTP layer. Thin on purpose: validation, request ids, error shapes and logging only."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from bfs_reg_copilot.api.auth import KeyChecker
from bfs_reg_copilot.api.metrics import CONTENT_TYPE, Metrics
from bfs_reg_copilot.api.ratelimit import TokenBuckets
from bfs_reg_copilot.api.schemas import AskRequest, AskResponse, ErrorResponse
from bfs_reg_copilot.api.service import AnswerService, ServiceError, timed

log = logging.getLogger("bfs_reg_copilot.api")

STATIC = Path(__file__).parent / "static"
# The page loads one script and one stylesheet from its own origin and talks only to its own origin.
PAGE_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
PAGE_HEADERS = {
    "Content-Security-Policy": PAGE_CSP,
    "Cache-Control": "no-cache",
    "X-Frame-Options": "DENY",
}
PAGE_FILES = ("index.html", "app.js", "app.css")
NO_STORE_PATHS = frozenset({"/ask", "/ready", "/status", "/metrics", "/health"})
# Everything that costs model time or describes the deployment needs the key. The probes and the
# page itself stay open: Kubernetes cannot send a key to /health and /ready, and the page holds
# no data.
PROTECTED_PATHS = frozenset({"/ask", "/status", "/metrics"})


def _error(request_id: str, status: int, kind: str, detail: str) -> JSONResponse:
    body = ErrorResponse.model_validate({"request_id": request_id, "error": kind, "detail": detail})
    headers = {"X-Request-ID": request_id}
    if status == 503:
        headers["Retry-After"] = "5"
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


def create_app(
    service: AnswerService,
    info: Mapping[str, str] | None = None,
    metrics: Metrics | None = None,
    api_key: str | None = None,
    rate_limiter: TokenBuckets | None = None,
) -> FastAPI:
    guard = KeyChecker(api_key) if api_key else None
    facts = dict(info or {})
    stats = metrics if metrics is not None else Metrics(facts)
    if service.usage_sink is None:
        service.usage_sink = stats.record_model_usage
    if service.timing_sink is None:
        service.timing_sink = stats.record_model_timing
    page = {name: (STATIC / name).read_text(encoding="utf-8") for name in PAGE_FILES}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        service.close()

    app = FastAPI(
        title="BFS regulatory copilot",
        version="0.1.0",
        description=(
            "Baseline research assistant over public Canadian financial-regulation sources. "
            "Answers are model output: check them against the cited passage."
        ),
        lifespan=lifespan,
        # The interactive docs describe every endpoint: off whenever a key is required.
        docs_url=None if guard else "/docs",
        redoc_url=None if guard else "/redoc",
        openapi_url=None if guard else "/openapi.json",
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness only: the process is up. Does not touch the database or the model."""
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> JSONResponse:
        """Readiness: the database and the model can be reached."""
        request_id = uuid.uuid4().hex
        try:
            service.ready()
        except ServiceError as exc:
            stats.record_ready(False)
            if exc.dependency:
                stats.record_dependency_failure(exc.dependency)
            return _error(request_id, exc.status, exc.kind, exc.detail)
        stats.record_ready(True)
        return JSONResponse({"status": "ready"})

    @app.post("/ask", response_model=AskResponse, responses={502: {"model": ErrorResponse}})
    def ask(body: AskRequest) -> JSONResponse:
        # The id is always generated here; a client-supplied one could forge log lines.
        request_id = uuid.uuid4().hex
        started = time.monotonic()
        stats.ask_started()
        try:
            result, latency_ms = timed(lambda: service.ask(body.question))
        except ServiceError as exc:
            stats.record_ask(exc.kind, time.monotonic() - started)
            if exc.dependency:
                stats.record_dependency_failure(exc.dependency)
            log.info(
                "ask request_id=%s error=%s dependency=%s",
                request_id,
                exc.kind,
                exc.dependency or "-",
            )
            return _error(request_id, exc.status, exc.kind, exc.detail)
        except Exception:
            stats.record_ask("internal", time.monotonic() - started)
            log.exception("ask request_id=%s unexpected failure", request_id)
            return _error(request_id, 500, "internal", "Unexpected error.")
        finally:
            stats.ask_finished()
        stats.record_ask(
            result.outcome, latency_ms / 1000, len(result.citations), result.unverified
        )
        # The question text is deliberately not logged: questions can hold client details.
        log.info(
            "ask request_id=%s outcome=%s citations=%d unverified=%d latency_ms=%d "
            "question_chars=%d",
            request_id,
            result.outcome,
            len(result.citations),
            result.unverified,
            latency_ms,
            len(body.question),
        )
        response = AskResponse(
            request_id=request_id,
            outcome=result.outcome,
            answer=result.answer,
            citations=result.citations,
            unverified_citations=result.unverified,
            latency_ms=latency_ms,
        )
        return JSONResponse(response.model_dump(mode="json"), headers={"X-Request-ID": request_id})

    @app.middleware("http")
    async def rate_limit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Registered before require_key, so it runs after it: only callers who hold the key can use
        # up an allowance, and a stranger can never lock a real user out. It runs before the body is
        # parsed, so a refused question costs almost nothing and never reaches the model.
        if rate_limiter is not None and request.method == "POST" and request.url.path == "/ask":
            client = request.client.host if request.client else "unknown"
            wait = rate_limiter.take(client)
            if wait > 0:
                request_id = uuid.uuid4().hex
                stats.record_rate_limited()
                # The client's address is deliberately not logged.
                log.info("ratelimit request_id=%s denied retry_after=%d", request_id, wait)
                limited = _error(
                    request_id,
                    429,
                    "rate_limited",
                    f"Too many questions. Try again in {wait} seconds.",
                )
                limited.headers["Retry-After"] = str(wait)
                return limited
        return await call_next(request)

    @app.middleware("http")
    async def require_key(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # A middleware, not a route dependency: the key is checked before the body is parsed, so
        # an unauthenticated caller learns nothing, not even what a valid request looks like.
        if (
            guard is not None
            and request.url.path in PROTECTED_PATHS
            and not guard.accepts(request.headers.get("authorization"))
        ):
            request_id = uuid.uuid4().hex
            stats.record_auth_failure()
            log.info("auth request_id=%s path=%s denied", request_id, request.url.path)
            denied = _error(request_id, 401, "unauthorized", "A valid access key is required.")
            denied.headers["WWW-Authenticate"] = "Bearer"
            return denied
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path in NO_STORE_PATHS:
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(page["index.html"], headers=PAGE_HEADERS)

    @app.get("/static/app.js", include_in_schema=False)
    def script() -> Response:
        return Response(page["app.js"], media_type="text/javascript", headers=PAGE_HEADERS)

    @app.get("/static/app.css", include_in_schema=False)
    def stylesheet() -> Response:
        return Response(page["app.css"], media_type="text/css", headers=PAGE_HEADERS)

    @app.get("/status")
    def status() -> JSONResponse:
        """What is running and how it has been doing. Does not touch the database or the model."""
        body = {**facts, "corpus_fingerprint": service.corpus_fingerprint, **stats.snapshot()}
        return JSONResponse(body)

    @app.get("/metrics", include_in_schema=False)
    def metrics_text() -> Response:
        return Response(stats.render(), media_type=CONTENT_TYPE)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        request_id = uuid.uuid4().hex
        log.error("unhandled %s request_id=%s", type(exc).__name__, request_id)
        return _error(request_id, 500, "internal", "Unexpected error.")

    return app
