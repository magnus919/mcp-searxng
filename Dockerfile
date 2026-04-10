# syntax=docker/dockerfile:1.7
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# uv for fast, deterministic installs
RUN pip install --no-cache-dir uv

WORKDIR /app

# Copy metadata and source, then install.
COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .

# Run as a non-root system user.
RUN useradd --system --uid 1001 --no-create-home --shell /usr/sbin/nologin mcp \
    && chown -R mcp:mcp /app
USER mcp

# The bind port is configured at runtime via MCP_PORT. No EXPOSE is
# hardcoded — docker-compose.yml publishes whatever MCP_PORT you set in .env.

CMD ["python", "-m", "mcp_searxng"]
