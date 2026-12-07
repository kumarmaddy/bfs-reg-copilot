# syntax=docker/dockerfile:1
# The API image (Phase 4, slice 4-1). Two stages: the build stage has the installer, the runtime stage does not.
# Build:  docker build --build-arg UV_VERSION=<your uv version> -t bfs-reg-copilot:dev .
# The image holds code only: no corpus text, no database, no secrets. Those arrive at run time.
# Base image: pin to a digest in CI [to verify]; the tag below moves.

ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim AS build
ARG UV_VERSION
RUN test -n "$UV_VERSION" || (echo "pass --build-arg UV_VERSION=<version>" && false)
RUN pip install --no-cache-dir "uv==${UV_VERSION}"
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
# Dependencies first so this layer is reused when only the code changes.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:${PYTHON_VERSION}-slim AS runtime
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
# Liveness only; Kubernetes uses /health and /ready itself (slice 4-2).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
# --allow-remote is needed because the container listens on all its addresses. The API has no
# authentication yet (RAID I-7, slice 4-4): publish the port to 127.0.0.1 only, never to a network.
CMD ["python", "-m", "bfs_reg_copilot.api", "--host", "0.0.0.0", "--port", "8000", "--allow-remote"]
