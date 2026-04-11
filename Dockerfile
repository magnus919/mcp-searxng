# syntax=docker/dockerfile:1.7
FROM python:3.12-slim-bookworm@sha256:762eacdf75b7ab27e4f4e852e50aaf9fb66105267208615ac0a81fceb9339bf1

# Install uv from the official image (faster than pip install uv).
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies layer -- cached unless pyproject.toml or uv.lock changes.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Project source layer.
COPY src ./src
COPY README.md LICENSE.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Run as a non-root system user.
RUN useradd --system --uid 1001 --no-create-home --shell /usr/sbin/nologin mcp \
    && chown -R mcp:mcp /app
USER mcp

# The bind port is configured at runtime via MCP_PORT. No EXPOSE is
# hardcoded -- docker-compose.yml publishes whatever MCP_PORT you set in .env.

CMD ["python", "-m", "mcp_searxng"]
