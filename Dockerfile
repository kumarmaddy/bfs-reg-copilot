# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# The API image (Phase 4, slice 4-1). Two stages: the build stage has the installer, the runtime stage does not.
# Build:  docker build --build-arg UV_VERSION=<your uv version> -t bfs-reg-copilot:dev .
# The image holds code only: no corpus text, no database, no secrets. Those arrive at run time.
# The frontend and both base images are pinned by digest (slice 4-7); Dependabot proposes updates.

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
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

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --no-create-home app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
# Liveness only; Kubernetes uses /health and /ready itself (slice 4-2).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
# --allow-remote is needed because the container listens on all its addresses. The server then
# refuses to start unless BFS_API_KEY is set (RAID I-7, slice 4-5): pass it with -e or a Secret.
CMD ["python", "-m", "bfs_reg_copilot.api", "--host", "0.0.0.0", "--port", "8000", "--allow-remote"]
