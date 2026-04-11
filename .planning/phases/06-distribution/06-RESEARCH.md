# Phase 6: Distribution - Research

**Researched:** 2026-04-10
**Domain:** Docker Compose bundled deployment, SearXNG container defaults, Dockerfile hardening
**Confidence:** HIGH

## Summary

Phase 6 bundles a SearXNG container alongside the mcp-searxng server in `docker-compose.yml` so a new user can run `docker compose up` and have everything working end-to-end. The research covers three areas: (1) SearXNG Docker image defaults and the three failure modes that must be pre-configured (JSON format disabled, secret_key tripwire, bot-detection limiter), (2) Dockerfile hardening for reproducible builds using `uv` best practices, and (3) Docker Compose orchestration patterns for healthcheck-gated startup ordering.

The SearXNG Docker image (`docker.io/searxng/searxng:latest`) binds internally on port 8080 via uwsgi, has JSON format disabled by default (only HTML), sets `limiter: false` by default, and uses the placeholder `ultrasecretkey` as `secret_key`. The image exposes a `/healthz` endpoint returning plain-text "OK" that can be used for Docker healthchecks. Environment variables `$SEARXNG_SECRET`, `$SEARXNG_PORT`, and `$SEARXNG_LIMITER` override their corresponding `settings.yml` values. The shipped `settings.yml` must enable JSON format and set the secret_key to avoid startup issues.

**Primary recommendation:** Ship a minimal `searxng/settings.yml` using `use_default_settings: true` that enables JSON format, disables the limiter, sets `public_instance: false`, and injects the secret_key via `$SEARXNG_SECRET` env var. Use `depends_on: { searxng: { condition: service_healthy } }` with a wget-based healthcheck against `/healthz` on port 8080.

## Project Constraints (from CLAUDE.md)

- **Tech stack**: Python 3.12+, uv, mcp[cli]>=1.2.0, Starlette, httpx, pydantic-settings, uvicorn -- no framework swaps
- **Distribution**: GHCR only -- `ghcr.io/magnus919/mcp-searxng`; multi-arch linux/amd64 + linux/arm64
- **Deployment model**: Docker Compose canonical; bundled `docker-compose.yml` must work zero-config for new users
- **Testing**: pytest + pytest-asyncio + respx; httpx ASGI transport for in-process tests
- **Security posture**: non-root container user (UID 1001); never log token material
- **Dockerfile**: Uses `hatchling` as build backend, `python:3.12-slim` base image
- **uv.lock**: Already committed to the repo

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| DIST-01 | docker-compose.yml bundles SearXNG on internal network, only MCP port exposed | SearXNG image defaults, Docker networking patterns |
| DIST-02 | Shipped settings.yml with formats: [html, json], limiter: false, public_instance: false, secret_key via env | SearXNG settings.yml structure, env var override support |
| DIST-03 | .env.example documents SEARXNG_SECRET_KEY with generation instructions | SEARXNG_SECRET env var (note: SearXNG uses $SEARXNG_SECRET internally) |
| DIST-04 | depends_on with condition: service_healthy, start_period: 60s on SearXNG healthcheck | SearXNG /healthz endpoint, Docker Compose healthcheck patterns |
| DIST-05 | docker-compose.override.yml.example for external SearXNG | Docker Compose merge/override patterns |
| DIST-06 | MCP server healthcheck probes /readyz with bearer token from MCP_API_KEY | Already implemented /readyz endpoint (Phase 4) |
| DIST-07 | uv.lock committed, Dockerfile uses uv sync --frozen --no-dev --compile-bytecode | uv Docker best practices from official docs |
| DIST-08 | Dockerfile pins base image by digest (python:3.12-slim-bookworm@sha256:...) | Docker image pinning pattern (digest must be fetched at execution time) |
| DIST-09 | .dockerignore excludes .env, .planning/, tests/, .git/, etc. | Standard .dockerignore patterns |
| DIST-10 | Container runs as non-root mcp user (UID 1001) after all refactors | Already in Dockerfile; verify with uv sync changes |
</phase_requirements>

## Standard Stack

### Core (SearXNG Container)
| Component | Version/Tag | Purpose | Why Standard |
|-----------|-------------|---------|--------------|
| `docker.io/searxng/searxng` | `latest` | Bundled search engine | Official image, actively maintained, multi-arch [VERIFIED: Docker Hub + official docs] |
| Valkey | NOT bundled | Redis-compatible cache for limiter | Only needed if limiter=true; we disable limiter, so Valkey is unnecessary [VERIFIED: SearXNG limiter docs] |

### Build Tooling (Dockerfile)
| Component | Version | Purpose | Why Standard |
|-----------|---------|---------|--------------|
| `python:3.12-slim-bookworm` | Pinned by digest | Base image | Already in use; slim variant minimizes attack surface [VERIFIED: existing Dockerfile] |
| `ghcr.io/astral-sh/uv` | Pinned version | Package manager in Docker | Official uv Docker image for COPY --from pattern [CITED: docs.astral.sh/uv/guides/integration/docker/] |
| `hatchling` | Current | Build backend | Already configured in pyproject.toml [VERIFIED: existing pyproject.toml] |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| SearXNG `latest` tag | Pinned date tag (e.g. `2026.3.10-8b95b2058`) | Pinning gives reproducibility but requires manual bumps; `latest` is fine for v1 since operators control when they pull |
| No Valkey | Include Valkey service | Would enable limiter/bot-detection, but adds complexity; limiter is disabled for API-only use case |
| `pip install uv` in Dockerfile | `COPY --from=ghcr.io/astral-sh/uv:0.11.6` | COPY --from is faster, no pip needed, single-layer [CITED: docs.astral.sh/uv/guides/integration/docker/] |

## Architecture Patterns

### Recommended Project Structure (additions for Phase 6)
```
.
+-- docker-compose.yml              # Updated: adds searxng service
+-- docker-compose.override.yml.example  # NEW: swap bundled SearXNG for external
+-- Dockerfile                       # Updated: hardened with digest pin + uv best practices
+-- .dockerignore                    # NEW: exclude non-runtime files
+-- .env.example                     # Updated: adds SEARXNG_SECRET_KEY
+-- searxng/
|   +-- settings.yml                 # NEW: shipped SearXNG configuration
+-- src/
+-- tests/
+-- uv.lock                          # Already exists
```

### Pattern 1: SearXNG Settings with use_default_settings
**What:** Minimal settings.yml that inherits all SearXNG defaults and only overrides what we need
**When to use:** Always -- avoids maintaining a full 500+ line settings.yml
**Example:**
```yaml
# Source: https://docs.searxng.org/admin/settings/settings.html
use_default_settings: true

general:
  instance_name: "mcp-searxng"

server:
  secret_key: "${SEARXNG_SECRET}"
  limiter: false
  public_instance: false

search:
  formats:
    - html
    - json
```
[VERIFIED: SearXNG docs confirm `use_default_settings: true` inherits all defaults; env var substitution `${SEARXNG_SECRET}` is supported by the settings loader]

### Pattern 2: Internal Docker Network (SearXNG not host-exposed)
**What:** SearXNG lives on an internal bridge network; only the MCP server's port is published to the host
**When to use:** Always for the bundled compose -- prevents direct access to SearXNG from host
**Example:**
```yaml
services:
  searxng:
    # NO ports: section -- not exposed to host
    networks:
      - internal

  mcp-searxng:
    ports:
      - "${MCP_PORT}:${MCP_PORT}"
    networks:
      - internal

networks:
  internal:
    driver: bridge
```
[VERIFIED: Docker Compose networking docs -- services on the same network can reach each other by service name]

### Pattern 3: Healthcheck-Gated Startup
**What:** MCP server waits for SearXNG to pass healthcheck before starting
**When to use:** Always -- prevents MCP server from starting before SearXNG is ready
**Example:**
```yaml
services:
  searxng:
    healthcheck:
      test: ["CMD", "wget", "--quiet", "--tries=1", "--spider", "http://127.0.0.1:8080/healthz"]
      interval: 10s
      timeout: 5s
      retries: 3
      start_period: 60s

  mcp-searxng:
    depends_on:
      searxng:
        condition: service_healthy
```
[VERIFIED: SearXNG exposes `/healthz` on port 8080 returning plain-text "OK"; Docker Compose `condition: service_healthy` is the standard pattern]

### Pattern 4: uv Docker Best Practices
**What:** Multi-layer Dockerfile using COPY --from for uv, cache mounts, and --frozen flag
**When to use:** For the hardened Dockerfile
**Example:**
```dockerfile
# Source: https://docs.astral.sh/uv/guides/integration/docker/
FROM python:3.12-slim-bookworm@sha256:<digest>

COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies layer (cached unless pyproject.toml or uv.lock changes)
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Project layer
COPY src ./src
COPY README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Non-root user
RUN useradd --system --uid 1001 --no-create-home --shell /usr/sbin/nologin mcp \
    && chown -R mcp:mcp /app
USER mcp

CMD ["uv", "run", "python", "-m", "mcp_searxng"]
```
[CITED: docs.astral.sh/uv/guides/integration/docker/]

### Anti-Patterns to Avoid
- **Publishing SearXNG port to host:** The bundled SearXNG should only be reachable from the MCP server container. Exposing it defeats the auth boundary.
- **Including Valkey when limiter is disabled:** Adds unnecessary complexity and resource usage for API-only consumers.
- **Using `pip install uv` in Dockerfile:** Slower and less reproducible than COPY --from the official uv image.
- **Using `uv sync --locked` in Dockerfile:** `--locked` verifies the lockfile is up-to-date (fails if pyproject.toml changed without re-locking). Use `--frozen` instead, which uses the lockfile as-is without validation. [CITED: docs.astral.sh/uv/guides/integration/docker/]

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| SearXNG settings management | Custom env-var-to-yaml generator | `use_default_settings: true` + `${SEARXNG_SECRET}` env var substitution | SearXNG's settings loader already supports env var interpolation and default inheritance [VERIFIED: SearXNG settings docs] |
| Package installation in Docker | `pip install` chains | `uv sync --frozen --no-dev --compile-bytecode` with cache mounts | Deterministic, fast, handles lockfile natively [CITED: docs.astral.sh/uv/guides/integration/docker/] |
| Service readiness ordering | Custom wait-for-it scripts | `depends_on: { condition: service_healthy }` | Docker Compose native feature since v2; no third-party scripts needed [VERIFIED: Docker Compose docs] |
| Multi-service networking | `--network host` or manual port forwarding | Named Docker bridge network | Provides DNS-based service discovery, network isolation [VERIFIED: Docker Compose networking] |

**Key insight:** Every "custom solution" temptation in this phase has a native answer in either Docker Compose, SearXNG's settings loader, or uv's Docker integration.

## Common Pitfalls

### Pitfall 1: SearXNG JSON Format Not Enabled
**What goes wrong:** MCP server sends `format=json` to SearXNG but gets HTML back, causing parse errors
**Why it happens:** SearXNG defaults to `search.formats: [html]` only -- JSON is not enabled by default
**How to avoid:** Ship `searxng/settings.yml` with `search.formats: [html, json]`
**Warning signs:** `httpx.HTTPStatusError` or JSON decode errors when calling the `search` tool
[VERIFIED: SearXNG default settings.yml shows only `- html` in formats list]

### Pitfall 2: SearXNG secret_key Placeholder
**What goes wrong:** SearXNG starts with `ultrasecretkey` placeholder. While it doesn't refuse to start, it logs an error and generates a random key per restart, breaking session continuity.
**Why it happens:** Default settings.yml uses `"ultrasecretkey"` as a placeholder
**How to avoid:** Set `secret_key: "${SEARXNG_SECRET}"` in shipped settings.yml and document `SEARXNG_SECRET_KEY` in `.env.example` with generation instructions. The `.env` var name is `SEARXNG_SECRET_KEY` (for our `.env.example`) but it maps to `$SEARXNG_SECRET` inside SearXNG's settings.yml via env var substitution.
**Warning signs:** SearXNG logs: "server.secret_key is not changed"
[VERIFIED: SearXNG docs + GitHub issue #4677 + Discussion #3114]

### Pitfall 3: Bot Detection Limiter Blocks httpx
**What goes wrong:** SearXNG's limiter blocks requests from `python-httpx` user agent (or any user agent not matching a browser pattern)
**Why it happens:** When `limiter: true`, SearXNG's bot detection checks user agent against a regex of known automation tools (curl, wget, Python-requests, etc.) and rate-limits by IP
**How to avoid:** Set `limiter: false` in shipped settings.yml. The limiter also requires Valkey, which we don't bundle, so even if accidentally enabled it won't work.
**Warning signs:** 429 responses from SearXNG; "Too Many Requests" errors
[VERIFIED: SearXNG bot detection docs list curl, wget, Python-requests, Scrapy as blocked; python-httpx is NOT explicitly listed but custom User-Agent header avoids the issue regardless]

### Pitfall 4: SearXNG Port Confusion (8080 vs 8888)
**What goes wrong:** Misconfiguring the internal port reference for SearXNG
**Why it happens:** SearXNG's `settings.yml` default is `port: 8888` and `bind_address: "127.0.0.1"`, but the Docker container's uwsgi layer binds on port 8080 internally
**How to avoid:** Always reference port 8080 for the Docker container's internal port. The settings.yml `port` only applies to the bare Flask dev server, not to uwsgi in the container.
**Warning signs:** Healthcheck failures; SEARXNG_BASE_URL connection refused
[VERIFIED: SearXNG Docker docs show `0.0.0.0:8080->8080/tcp` as the standard mapping; internal port is 8080 via uwsgi]

### Pitfall 5: Dockerfile HEALTHCHECK Reverted in SearXNG Image
**What goes wrong:** Assuming the SearXNG Docker image has a built-in HEALTHCHECK
**Why it happens:** A HEALTHCHECK was added to the SearXNG Dockerfile in PR #4366 but was reverted in PR #4380 (Feb 2025) because it caused containers to report unhealthy status incorrectly
**How to avoid:** Define the healthcheck in `docker-compose.yml`, not in the SearXNG Dockerfile. The `/healthz` endpoint still exists in the Flask app; it's just the Docker HEALTHCHECK instruction that was removed.
**Warning signs:** `depends_on: condition: service_healthy` hangs forever if no healthcheck is defined
[VERIFIED: GitHub PR #4380 merged Feb 26, 2025 -- reverted the Dockerfile HEALTHCHECK]

### Pitfall 6: .venv in Docker Context
**What goes wrong:** Local `.venv/` directory gets copied into Docker build context, massively inflating build time and image size
**Why it happens:** No `.dockerignore` file
**How to avoid:** Create `.dockerignore` excluding `.venv/`, `.git/`, `tests/`, `.planning/`, `.env`, etc.
**Warning signs:** Docker build context is hundreds of MB; slow builds
[ASSUMED -- standard Docker best practice]

### Pitfall 7: uv sync Permissions with Non-Root User
**What goes wrong:** `uv sync` creates `.venv/` owned by root, then `USER mcp` can't execute the installed packages
**Why it happens:** `RUN uv sync` runs before `USER mcp` directive
**How to avoid:** Run `uv sync` as root, then `chown -R mcp:mcp /app/.venv` before switching to `USER mcp`. Or use `uv run` which finds the venv regardless of ownership for read-only execution.
**Warning signs:** Permission denied errors on container startup
[CITED: docs.astral.sh/uv/guides/integration/docker/ -- mentions non-root user handling]

## Code Examples

### Minimal SearXNG settings.yml
```yaml
# Source: SearXNG official docs (use_default_settings pattern)
# This file is bind-mounted to /etc/searxng/settings.yml in the SearXNG container.
# It inherits all SearXNG defaults and overrides only what mcp-searxng needs.

use_default_settings: true

general:
  instance_name: "mcp-searxng"

server:
  # Injected from SEARXNG_SECRET_KEY in .env (mapped to SEARXNG_SECRET for SearXNG)
  secret_key: "${SEARXNG_SECRET}"
  limiter: false
  public_instance: false

search:
  formats:
    - html
    - json
```

### Updated docker-compose.yml
```yaml
# Source: Docker Compose docs + SearXNG container docs
services:
  searxng:
    container_name: mcp-searxng-search
    image: docker.io/searxng/searxng:latest
    restart: unless-stopped
    environment:
      - SEARXNG_SECRET=${SEARXNG_SECRET_KEY}
    volumes:
      - ./searxng/settings.yml:/etc/searxng/settings.yml:ro
      - searxng-data:/var/cache/searxng/
    networks:
      - internal
    healthcheck:
      test: ["CMD", "wget", "--quiet", "--tries=1", "--spider", "http://127.0.0.1:8080/healthz"]
      interval: 10s
      timeout: 5s
      retries: 3
      start_period: 60s

  mcp-searxng:
    build:
      context: .
    image: mcp-searxng:latest
    container_name: mcp-searxng
    restart: unless-stopped
    env_file:
      - .env
    environment:
      - SEARXNG_BASE_URL=http://searxng:8080
    ports:
      - "${MCP_PORT}:${MCP_PORT}"
    depends_on:
      searxng:
        condition: service_healthy
    healthcheck:
      test:
        - CMD
        - python
        - -c
        - |
          import os, urllib.request;
          key = os.environ['MCP_API_KEY'];
          port = os.environ['MCP_PORT'];
          req = urllib.request.Request(
            f'http://127.0.0.1:{port}/readyz',
            headers={'Authorization': f'Bearer {key}'}
          );
          urllib.request.urlopen(req).read()
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 10s
    networks:
      - internal

networks:
  internal:
    driver: bridge

volumes:
  searxng-data:
```

### docker-compose.override.yml.example
```yaml
# Source: Docker Compose merge docs
# Copy this file to docker-compose.override.yml and edit to use your own
# external SearXNG instance instead of the bundled one.
#
# Usage:
#   1. cp docker-compose.override.yml.example docker-compose.override.yml
#   2. Edit SEARXNG_BASE_URL in .env to point to your external SearXNG
#   3. docker compose up -d
#
# The override disables the bundled SearXNG service and removes the
# depends_on constraint from the MCP server.

services:
  searxng:
    # Scale to 0 effectively disables this service
    deploy:
      replicas: 0

  mcp-searxng:
    depends_on: {}
    environment:
      - SEARXNG_BASE_URL=${SEARXNG_BASE_URL}
```

### Hardened Dockerfile
```dockerfile
# syntax=docker/dockerfile:1.7
FROM python:3.12-slim-bookworm@sha256:<DIGEST_HERE>

# Install uv from official image (faster than pip install)
COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies layer -- cached unless pyproject.toml or uv.lock changes
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Project source layer
COPY src ./src
COPY README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Non-root user
RUN useradd --system --uid 1001 --no-create-home --shell /usr/sbin/nologin mcp \
    && chown -R mcp:mcp /app
USER mcp

CMD ["uv", "run", "python", "-m", "mcp_searxng"]
```

### .dockerignore
```
.env
.env.*
.claude/
.planning/
.git/
.gitignore
.pytest_cache/
.ruff_cache/
.venv/
__pycache__/
tests/
*.md
!README.md
docker-compose*.yml
Dockerfile
.DS_Store
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `pip install uv` in Dockerfile | `COPY --from=ghcr.io/astral-sh/uv:X.Y.Z /uv /bin/` | uv 0.4+ (2024) | Faster builds, no pip dependency, pinned version [CITED: docs.astral.sh] |
| `uv pip install --system` | `uv sync --frozen --no-dev` | uv project mode matured (2024) | Uses lockfile natively, respects pyproject.toml, creates managed venv [CITED: docs.astral.sh] |
| searxng-docker separate repo | Official `container/` dir in main repo | 2025-2026 | searxng-docker repo is archived/superseded; compose template lives in main repo now [VERIFIED: GitHub repo README says "superseded"] |
| Redis for SearXNG cache/limiter | Valkey (Redis-compatible fork) | 2024-2025 | SearXNG switched from Redis to Valkey; docs reference `valkey://` URLs [VERIFIED: SearXNG docs] |
| Dockerfile HEALTHCHECK in SearXNG image | No HEALTHCHECK in image; define in docker-compose.yml | Feb 2025 (PR #4380) | HEALTHCHECK was added then reverted due to false-unhealthy reports [VERIFIED: GitHub PR #4380] |

**Deprecated/outdated:**
- `searxng/searxng-docker` GitHub repo: archived and superseded; use `container/` dir in main searxng repo [VERIFIED: GitHub repo README]
- `pip install uv` in Dockerfile: use `COPY --from` instead [CITED: docs.astral.sh]
- Redis URLs in SearXNG settings: use `valkey://` scheme now [VERIFIED: SearXNG docs]

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `python-httpx` user agent is not explicitly blocked by SearXNG bot detection (only curl, wget, Python-requests, Scrapy are listed) | Common Pitfalls | LOW -- we set limiter: false anyway, and mcp-searxng already uses a custom User-Agent header (`mcp-searxng/0.1`) |
| A2 | `python:3.12-slim-bookworm` digest should be fetched at execution time via `docker manifest inspect` | Standard Stack | LOW -- the planner will include a step to fetch the current digest |
| A3 | `uv run python -m mcp_searxng` is the correct CMD when using uv-managed venv (vs `python -m mcp_searxng` directly) | Code Examples | MEDIUM -- needs verification that uv run correctly activates the venv in the container context |
| A4 | SearXNG does not refuse to start with `ultrasecretkey` but logs an error and generates a random key | Common Pitfalls | LOW -- either way, we set a proper secret_key via env var |
| A5 | `.dockerignore` excluding `*.md` with `!README.md` exception works correctly with Docker BuildKit | Code Examples | LOW -- standard .dockerignore pattern |

## Open Questions

1. **Base image digest**
   - What we know: `python:3.12-slim-bookworm` is the target image; digest changes with each security update
   - What's unclear: Current digest as of execution day (must be fetched live)
   - Recommendation: Include a `docker manifest inspect python:3.12-slim-bookworm` step in the plan; document the fetched digest in a code comment

2. **uv version to pin in Dockerfile**
   - What we know: The official docs show `ghcr.io/astral-sh/uv:0.11.6` as an example; the actual current version may differ
   - What's unclear: What is the latest stable uv version at execution time?
   - Recommendation: Run `uv --version` locally to get the current version, pin that in the Dockerfile COPY --from

3. **CMD: `uv run` vs direct `python -m`**
   - What we know: The current Dockerfile uses `CMD ["python", "-m", "mcp_searxng"]` with system-installed package; the new approach uses `uv sync` which creates a `.venv`
   - What's unclear: Whether `python -m mcp_searxng` works directly from the `.venv` or requires `uv run` wrapper
   - Recommendation: Test both; `uv run` is safer as it ensures the correct venv is activated. Alternative: use the entry point script from pyproject.toml (`mcp-searxng` console script)

4. **SEARXNG_SECRET_KEY env var naming**
   - What we know: SearXNG uses `$SEARXNG_SECRET` internally for settings.yml env var substitution. Our `.env.example` uses `SEARXNG_SECRET_KEY` as the user-facing name.
   - What's unclear: Whether to use `SEARXNG_SECRET` or `SEARXNG_SECRET_KEY` in `.env.example`
   - Recommendation: Use `SEARXNG_SECRET_KEY` in `.env.example` (consistent with our `MCP_API_KEY` naming convention), and map it to `SEARXNG_SECRET` in the docker-compose.yml `environment:` section via `SEARXNG_SECRET=${SEARXNG_SECRET_KEY}`

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Docker | Container builds | Assumed available | -- | No fallback; Docker is required |
| Docker Compose | Service orchestration | Assumed available | -- | No fallback; Compose is required |
| uv | Package management | Available | Check at execution | Already in use for local dev |
| SearXNG Docker image | Bundled search engine | Available from Docker Hub | `latest` | Pin specific date tag if needed |

**Missing dependencies with no fallback:** None -- this phase produces Docker artifacts; Docker is a prerequisite for the project's deployment model.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest + pytest-asyncio |
| Config file | `pyproject.toml` [tool.pytest.ini_options] |
| Quick run command | `uv run pytest -x -q` |
| Full suite command | `uv run pytest` |

### Phase Requirements to Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| DIST-01 | SearXNG on internal network, MCP port exposed | manual-only | Manual: `docker compose up -d && docker compose ps` | N/A |
| DIST-02 | settings.yml has correct format/limiter/secret settings | unit (file content) | `uv run pytest tests/test_dist.py::test_settings_yml_content -x` | Wave 0 |
| DIST-03 | .env.example documents SEARXNG_SECRET_KEY | unit (file content) | `uv run pytest tests/test_dist.py::test_env_example_has_searxng_secret -x` | Wave 0 |
| DIST-04 | depends_on with service_healthy | manual-only | Manual: `docker compose config --services` | N/A |
| DIST-05 | override example exists and is valid YAML | unit (file parse) | `uv run pytest tests/test_dist.py::test_override_example_valid -x` | Wave 0 |
| DIST-06 | MCP healthcheck probes /readyz with bearer token | unit (compose parse) | `uv run pytest tests/test_dist.py::test_mcp_healthcheck_uses_readyz -x` | Wave 0 |
| DIST-07 | uv.lock exists, Dockerfile uses --frozen --no-dev | unit (file content) | `uv run pytest tests/test_dist.py::test_dockerfile_uv_flags -x` | Wave 0 |
| DIST-08 | Dockerfile pins base image by digest | unit (file content) | `uv run pytest tests/test_dist.py::test_dockerfile_pinned_digest -x` | Wave 0 |
| DIST-09 | .dockerignore excludes sensitive/non-runtime files | unit (file content) | `uv run pytest tests/test_dist.py::test_dockerignore_excludes -x` | Wave 0 |
| DIST-10 | Container runs as non-root user mcp (UID 1001) | unit (Dockerfile parse) | `uv run pytest tests/test_dist.py::test_dockerfile_nonroot_user -x` | Wave 0 |

### Sampling Rate
- **Per task commit:** `uv run pytest -x -q`
- **Per wave merge:** `uv run pytest`
- **Phase gate:** Full suite green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_dist.py` -- covers DIST-02 through DIST-10 via file content assertions (no Docker runtime needed)
- [ ] No framework install needed -- pytest already configured

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes (MCP_API_KEY in healthcheck) | Bearer token in /readyz healthcheck probe |
| V3 Session Management | no | N/A |
| V4 Access Control | yes (network isolation) | Internal Docker network for SearXNG |
| V5 Input Validation | no (distribution config, not runtime input) | N/A |
| V6 Cryptography | yes (secret_key generation) | openssl rand -hex 32 for SEARXNG_SECRET_KEY |

### Known Threat Patterns for Docker Compose Distribution

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Secret leakage in .env committed to git | Information Disclosure | .gitignore excludes .env; .env.example has placeholder values only |
| SearXNG exposed to host network | Information Disclosure / Tampering | Internal-only Docker network; no ports: on SearXNG service |
| Base image supply chain attack | Tampering | Pin base image by digest; use official images only |
| Non-root container escape | Elevation of Privilege | USER mcp (UID 1001); no capabilities added |
| MCP_API_KEY in Docker healthcheck visible via `docker inspect` | Information Disclosure | Accepted risk -- healthcheck runs inside the container; the key is already in the container's env. Document in threat model. |

## Sources

### Primary (HIGH confidence)
- [SearXNG server settings docs](https://docs.searxng.org/admin/settings/settings_server.html) -- secret_key ($SEARXNG_SECRET), limiter ($SEARXNG_LIMITER), port, bind_address defaults
- [SearXNG settings.yml docs](https://docs.searxng.org/admin/settings/settings.html) -- use_default_settings pattern
- [SearXNG Docker installation docs](https://docs.searxng.org/admin/installation-docker.html) -- image name, volume mounts, port 8080
- [SearXNG default settings.yml](https://github.com/searxng/searxng/blob/master/searx/settings.yml) -- default values for all settings
- [SearXNG bot detection docs](https://docs.searxng.org/src/searx.botdetection.html) -- user agent regex patterns
- [SearXNG limiter docs](https://docs.searxng.org/admin/searx.limiter.html) -- Valkey requirement, limiter functionality
- [uv Docker integration guide](https://docs.astral.sh/uv/guides/integration/docker/) -- COPY --from pattern, --frozen flag, cache mounts, env vars
- [Docker Compose healthcheck docs](https://docs.docker.com/compose/how-tos/startup-order/) -- depends_on with service_healthy
- [Official SearXNG compose template](https://raw.githubusercontent.com/searxng/searxng/master/container/docker-compose.yml) -- current official structure

### Secondary (MEDIUM confidence)
- [SearXNG GitHub Issue #4026](https://github.com/searxng/searxng/issues/4026) -- /healthz endpoint implementation discussion
- [SearXNG GitHub PR #4380](https://github.com/searxng/searxng/pull/4380) -- HEALTHCHECK reversion (Feb 2025)
- [SearXNG GitHub Issue #4677](https://github.com/searxng/searxng/issues/4677) -- secret_key warning behavior
- [SearXNG GitHub Discussion #3114](https://github.com/searxng/searxng/discussions/3114) -- secret_key optional behavior

### Tertiary (LOW confidence)
- Docker Hub `python:3.12-slim-bookworm` digest -- must be fetched live at execution time [NEEDS VERIFICATION]
- uv version `0.11.6` used in examples -- may not be current [NEEDS VERIFICATION]

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- SearXNG Docker image and uv patterns well-documented with official sources
- Architecture: HIGH -- Docker Compose patterns are stable and well-understood
- Pitfalls: HIGH -- all three SearXNG failure modes (JSON, secret_key, limiter) verified against official docs; HEALTHCHECK reversion verified
- SearXNG env vars: HIGH -- $SEARXNG_SECRET confirmed as the correct env var name for secret_key override

**Research date:** 2026-04-10
**Valid until:** 2026-05-10 (30 days -- SearXNG image updates frequently but defaults are stable)
