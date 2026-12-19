# syntax=docker/dockerfile:1
#
# Two images are built from this file:
#
#   python-services  every Python service; the Compose file picks the service
#                    with the container command (python -m <package>)
#   frontend         the built GUI served by nginx
#
# Build one target:  docker build --target python-services -t ops-copilot-python .

# --- Python services ---------------------------------------------------------
FROM python:3.12-slim AS python-services

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:${PATH}" \
    EMBEDDING_CACHE_PATH=/app/models

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.11.9 /uv /usr/local/bin/uv

# Dependencies first: this layer is rebuilt only when the lock file changes.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY libs ./libs
COPY connectors ./connectors
COPY rag ./rag
COPY apps/alarm-simulator ./apps/alarm-simulator
COPY apps/backend ./apps/backend
COPY mcp-servers ./mcp-servers
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Fetch the embedding model at build time, so a running container needs no
# network access and starts quickly.
RUN python -c "from rag.retrieval.factory import build_embedder; \
from rag.settings import RagSettings; \
build_embedder(RagSettings()).embed_query('warm up')"

# Run as an unprivileged user. /app/data holds the SQLite files and is the
# only path the services write to.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app/data /app/models
USER appuser

CMD ["python", "-m", "copilot"]

# --- GUI build ---------------------------------------------------------------
FROM node:24-alpine AS frontend-build

WORKDIR /build
COPY apps/frontend/package.json apps/frontend/package-lock.json ./
RUN npm ci
COPY apps/frontend ./
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
RUN npm run build

# --- GUI runtime -------------------------------------------------------------
FROM nginx:1.30.9-alpine AS frontend

COPY apps/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /build/dist /usr/share/nginx/html
EXPOSE 80
