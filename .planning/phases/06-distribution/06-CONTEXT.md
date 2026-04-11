# Phase 6: Distribution - Context

**Gathered:** 2026-04-11
**Status:** Ready for planning
**Mode:** auto

<domain>
## Phase Boundary

Bundle SearXNG into docker-compose.yml with shipped settings.yml, harden the Dockerfile with pinned digest + uv.lock + .dockerignore, and ship the override example.

**Requirements:** DIST-01 through DIST-10

**Success Criteria (from ROADMAP.md):**
1. `docker compose up -d` brings up SearXNG (internal network) + MCP server with depends_on service_healthy
2. Shipped `searxng/settings.yml` pre-configures formats:[html,json], limiter:false, public_instance:false, secret_key from env
3. uv.lock committed, Dockerfile pins base image by digest, uses uv sync --frozen, .dockerignore excludes non-runtime files
4. Container runs as non-root mcp user (UID 1001), docker-compose.override.yml.example shows external SearXNG swap
5. MCP server healthcheck probes /readyz with bearer token from MCP_API_KEY

</domain>

<decisions>
## Implementation Decisions

### Bundled SearXNG (DIST-01, DIST-02, DIST-04)
- **D-01:** Add `searxng` service to docker-compose.yml using `searxng/searxng:latest` image. Internal Docker network only — no host port mapping for SearXNG.
- **D-02:** Create `searxng/settings.yml` with: `search.formats: [html, json]`, `server.limiter: false`, `server.public_instance: false`, `server.secret_key: "${SEARXNG_SECRET_KEY}"`. Bind-mount into the SearXNG container.
- **D-03:** Set `SEARXNG_BASE_URL=http://searxng:8080` in docker-compose.yml environment for the mcp-searxng service (internal Docker DNS).
- **D-04:** Use `depends_on: { searxng: { condition: service_healthy } }` with SearXNG healthcheck. SearXNG exposes a healthcheck on its web port.
- **D-05:** Add `start_period: 60s` on SearXNG healthcheck to allow for slow startup.

### .env.example updates (DIST-03)
- **D-06:** Add `SEARXNG_SECRET_KEY` with generation instructions (`openssl rand -hex 32`). This is required for the bundled SearXNG.
- **D-07:** Ensure `MCP_HOST=0.0.0.0` is set in .env.example (Docker override for the 127.0.0.1 default).

### Docker Compose Override (DIST-05)
- **D-08:** Create `docker-compose.override.yml.example` showing how to use an external SearXNG instance instead of the bundled one (remove searxng service, set SEARXNG_BASE_URL to external URL).

### MCP Server Healthcheck (DIST-06)
- **D-09:** Change the MCP server healthcheck from /healthz to /readyz with bearer token injected from MCP_API_KEY.

### Dockerfile Hardening (DIST-07, DIST-08, DIST-10)
- **D-10:** Pin base image by digest: `FROM python:3.12-slim-bookworm@sha256:<digest>`. Use the current digest from research.
- **D-11:** Commit `uv.lock`. Use `uv sync --frozen --no-dev --compile-bytecode` in Dockerfile.
- **D-12:** Install `uv` via the official installer script (not pip), matching the approach recommended by Astral.
- **D-13:** Multi-stage or single-stage with proper `chown -R mcp:mcp /app` after all build steps.
- **D-14:** Container continues to run as non-root `mcp` user (UID 1001).

### .dockerignore (DIST-09)
- **D-15:** Create `.dockerignore` excluding: `.env`, `.env.*`, `.claude/`, `.planning/`, `tests/`, `.git`, `__pycache__/`, `.ruff_cache/`, `.pytest_cache/`, `.venv/`, `*.md` (except README.md if needed by build), `docker-compose*.yml`, `searxng/`.

### Claude's Discretion
- Exact SearXNG healthcheck command/endpoint
- Whether to use `uwsgi` or direct healthcheck for SearXNG
- Exact Docker digest (from research)
- uv installation method in Dockerfile

</decisions>

<deferred>
## Deferred Ideas
- Helm chart (v2 scope, DIST2-02)
- Docker Hub publishing (blocked by name collision, DIST2-01)
</deferred>

---

*Phase: 06-distribution*
*Context gathered: 2026-04-11*
