# mcp-searxng

## What This Is

An MCP (Model Context Protocol) server that exposes a SearXNG instance to AI agents over Streamable HTTP (and stdio), gated by bearer-token authentication and deployed as a Docker container. It is both the author's personal search tool for their own AI agent and an open-source project intended for public release so other operators can stand up the same capability without writing code.

## Core Value

An AI agent gets safe, complete access to a SearXNG instance through MCP, and a Docker/Linux operator can stand the whole thing up with `docker compose up` — no Python experience required.

## Requirements

### Validated

<!-- Inferred from the existing single-commit codebase. These already work. -->

- ✓ `search` MCP tool wrapping SearXNG `/search` with typed args (`query`, `categories`, `engines`, `language`, `pageno`, `time_range`, `safesearch`) — existing
- ✓ `list_engines` MCP tool wrapping SearXNG `/config` — existing
- ✓ Bearer-token auth on every request via `Authorization: Bearer <MCP_API_KEY>`, timing-safe comparison (`secrets.compare_digest`) — existing
- ✓ `/healthz` endpoint that bypasses authentication for orchestrator probes — existing
- ✓ Streamable HTTP transport (2025-03-26 MCP spec) via FastMCP + Starlette middleware — existing
- ✓ Docker Compose canonical deployment reading `.env` for both env and port mapping (no hardcoded port) — existing
- ✓ Non-root container user (`mcp` / UID 1001) — existing
- ✓ Apache 2.0 license — existing

### Active

<!-- v1 goals. Each is a hypothesis until shipped. -->

- [ ] **Complete `/search` parameter coverage** — add any SearXNG `/search` parameters not yet exposed on the `search` tool (e.g., `enabled_plugins`, autocomplete hint, `pageno` paging niceties) so the tool is a faithful wrapper of the upstream API
- [ ] **Full automated test suite** — pytest + pytest-asyncio + respx covering `BearerAuthMiddleware` (auth bypass/reject paths, `/healthz` short-circuit), `SearXNGClient` (param normalization, upstream error propagation, timeouts), and tool handlers (happy path + edge cases)
- [ ] **Input hardening** — length cap on `query`, pattern-validate `language`, reject control characters, validate list items where practical
- [ ] **Rate limiting + failed-auth audit log** — per-IP rate limit on `/mcp` and structured `logger.warning` on auth failures (client IP, classification, no token material)
- [ ] **Upstream retries with bounded backoff** — retry `ConnectError`, `ReadTimeout`, and specific 5xx upstream responses; never retry 4xx
- [ ] **Granular upstream timeouts** — `httpx.Timeout(connect=…, read=…, write=…, pool=…)` so connection issues fail fast
- [ ] **Structured logging** — JSON log format option (`LOG_FORMAT=json|text`), per-request `method`/`path`/`client_ip`/`status`/`duration_ms`/`tool_name`; demote raw query to `DEBUG`
- [ ] **Deeper health checks** — `/healthz` remains shallow/public; add a deeper readiness check that verifies upstream SearXNG reachability (authenticated or otherwise gated)
- [ ] **Reproducible builds** — commit `uv.lock`, pin the Docker base image by digest, add a `.dockerignore`
- [ ] **Graceful shutdown** — wire `SearXNGClient.aclose()` into a Starlette `lifespan` handler so httpx connections drain cleanly
- [ ] **stdio transport entry point** — opt-in `python -m mcp_searxng --stdio` (or equivalent) for MCP clients that only speak stdio, sharing the same tool registrations as HTTP
- [ ] **Bundled docker-compose.yml** — a reference compose file that runs both this MCP server and an upstream SearXNG container end-to-end, so `docker compose up` yields a working setup for new users
- [ ] **GitHub Actions CI** — on every PR and push to main: `ruff check`, `ruff format --check`, pytest, and `docker build` (smoke, not publish); required for merge
- [ ] **GHCR release pipeline** — on semver git tag (`v0.1.0`), build multi-arch (`linux/amd64`, `linux/arm64`) and publish to `ghcr.io/magnus919/mcp-searxng` with tags `X.Y.Z`, `X.Y`, `latest`; also push `:main` on main-branch commits
- [ ] **Public-facing documentation** — README covers the bundled-compose quick start, env var reference, verification steps, and Apache 2.0 license note; add a brief CHANGELOG tied to releases

### Out of Scope

<!-- Explicit exclusions with reasoning so they don't creep back in. -->

- **Additional MCP tools beyond `search` + `list_engines`** (e.g., autocomplete, instance stats, image proxy, engine error stats) — the author chose "complete the search tool" over "add more tools"; adding tools would expand test surface without serving the core use case
- **Alternative authentication** (OAuth, mTLS, user accounts, key rotation API) — bearer token is sufficient for the intended deployment (private LAN / personal agent) and keeps the threat model small
- **Query post-processing** (custom ranking, dedup, result rewriting) — trust upstream SearXNG; this server is a transparent wrapper
- **Multi-upstream / federation** — one SearXNG per deployment; anyone who needs more can run multiple instances
- **UI / web frontend** — SearXNG already has a UI; this project is MCP-only
- **Observability beyond structured logs** (Prometheus metrics, OpenTelemetry traces) — deferred; structured logs are enough for v1 operators, metrics can land in a later milestone if demand emerges
- **Persistent state / database** — intentionally stateless; no caches beyond in-process, no storage

## Context

This is a **brownfield** single-commit, pre-production repo. The existing four-file package (`config.py`, `searxng_client.py`, `server.py`, `__main__.py`) is intentionally thin and defensible — no architectural rewrite is planned. The codebase map in `.planning/codebase/` (ARCHITECTURE, STACK, STRUCTURE, CONVENTIONS, CONCERNS, TESTING, INTEGRATIONS) is the source of truth for current state.

The project owner is a **Docker and Linux operator**, not a professional Python engineer. Decisions should lean toward boring, well-documented, conventional choices rather than clever ones. The owner will be the one keeping the published project running and responding to issues.

The **primary consumer** for the owner's own use is a personal AI agent running on LAN, connected via Streamable HTTP. The **public audience** is other self-hosters who want to give their own AI clients access to SearXNG without writing code. Both audiences share the same build.

The codebase map's `CONCERNS.md` enumerates known production gaps (no tests, no CI, no rate limiting, no retries, no structured logging, shallow `/healthz`, no `uv.lock`, unpinned base image, raw query logging at INFO). The Active requirements above are the concrete plan to close those gaps before v1 publishes.

## Constraints

- **Tech stack**: Python 3.12+, `uv`, `mcp[cli]>=1.2.0` (FastMCP), Starlette, httpx, pydantic-settings, uvicorn — no framework swaps; stick with what's already here
- **License**: Apache 2.0 — already committed in `LICENSE.md`
- **CI/CD**: GitHub Actions free tier — effectively unlimited minutes for public repos; must not require paid runners or self-hosted infra
- **Distribution**: GHCR only — `ghcr.io/magnus919/mcp-searxng`; multi-arch `linux/amd64` + `linux/arm64`; semver via git tags (`vX.Y.Z` → `X.Y.Z`, `X.Y`, `latest`)
- **Deployment model**: Docker Compose canonical; a bundled `docker-compose.yml` must work zero-config for new users
- **Transports**: Streamable HTTP is primary (containerized use case); stdio is a secondary opt-in entry point sharing the same tool registrations
- **Auth**: Bearer token only, `secrets.compare_digest` comparison, `SecretStr` handling of `MCP_API_KEY`
- **Testing**: pytest + pytest-asyncio + respx; use httpx ASGI transport for in-process auth middleware tests; no live upstream dependency in CI
- **Security posture**: non-root container user (already in place); never log token material; never log full query at `INFO`

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| "Full SearXNG API" scoped to completing the `search` tool (not adding autocomplete/stats/image_proxy) | Owner chose the narrow option; keeps tool surface and test burden small. Research confirmed this is ~3 surgical changes (see `research/FEATURES.md`) | — Pending |
| v1 will be production-ready before publishing (not "tests + CI only") | Open-source first impressions matter; owner is a Docker/Linux operator who won't want to patch known rough edges later | — Pending |
| Bundle upstream SearXNG into the shipped `docker-compose.yml` as a v1 must-have | Zero-friction first run for new users; lets the README be a single `docker compose up` instead of prerequisite hunting. Known risk cluster (SearXNG defaults break JSON + `secret_key` + limiter) — must ship a pre-configured `settings.yml` | — Pending |
| Semver via git tags, multi-arch GHCR publish (`amd64` + `arm64`) | Users can pin versions and upgrade deliberately; works on Raspberry Pi, Apple Silicon, and cloud ARM without emulation. Use GitHub's native arm64 runners (`ubuntu-24.04-arm`, GA since Aug 2025) — NOT QEMU | — Pending |
| Support stdio transport alongside Streamable HTTP | Broader MCP client compatibility for public users even though the owner's own deployment is HTTP-only | — Pending |
| **Keep the name `mcp-searxng`** | Name collision with `ihor-sokoliuk/mcp-searxng` (TypeScript, Docker Hub) and an unrelated `mcp-searxng` on PyPI. GHCR path `ghcr.io/magnus919/mcp-searxng` is safe (namespaced under user). Distinguish via a prominent "Not affiliated with" note in README. Skip PyPI — distributed as a container, not a package | — Pending |
| MCP Streamable HTTP Origin header validation MUST land in hardening | Required by the 2025-03-26 spec to prevent DNS rebinding attacks against LAN-hosted MCP servers. Current middleware does not check Origin. Non-negotiable for a bearer-authed LAN service | — Pending |
| Rewrite the auth middleware as pure ASGI (not Starlette `BaseHTTPMiddleware`) | Starlette maintainers are deprecating `BaseHTTPMiddleware`; it has known streaming/contextvar/background-task bugs that compound with Streamable HTTP. ~30-line rewrite fixes 4 pitfall classes at once and enables cleaner Origin + case-insensitive bearer parsing | — Pending |
| Keep Apache 2.0 | Already chosen and committed in `LICENSE.md` | ✓ Good |
| Stick with the existing four-file package layout | Codebase map describes it as intentional and defensible; rewriting would add risk without value | ✓ Good |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd-complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-04-09 after initialization*
