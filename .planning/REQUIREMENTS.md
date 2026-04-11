# Requirements: mcp-searxng

**Defined:** 2026-04-10
**Core Value:** An AI agent gets safe, complete access to a SearXNG instance through MCP, and a Docker/Linux operator can stand the whole thing up with `docker compose up` — no Python experience required.
**Milestone:** v1 (production hardening + first public release on GHCR)

## v1 Requirements

Grouped by category. Every requirement is testable and atomic. "User" here is dual-sided: (a) the **AI agent** calling the MCP tools, and (b) the **operator** deploying the container.

### SEARCH — Complete `/search` parameter coverage

- [x] **SEARCH-01**: The `search` tool accepts `time_range="week"` and forwards it to SearXNG. (Bug fix — upstream accepts `day|week|month|year`; the current `Literal` silently rejects `"week"`.)
- [x] **SEARCH-02**: The `search` tool accepts a `timeout_limit: float | None = None` parameter that sets the upstream per-query engine-fanout timeout. The parameter is passed through to SearXNG `/search`.
- [x] **SEARCH-03**: The `search` tool's docstring documents all 8 SearXNG JSON response keys (adds `query` to the previously-listed 7) and the inline query syntax (`!bang`, `!!bang`, `:lang`, `<N`) that already works through SearXNG's query parser.

### TEST — Automated test suite

- [x] **TEST-01**: A `tests/` directory exists with `pytest`, `pytest-asyncio` (auto mode, function-scoped event loops), and `respx` installed and runnable via `uv run pytest`.
- [x] **TEST-02**: Tests exercise the full ASGI app in-process via `httpx.ASGITransport(app=build_app())` — zero live network, zero bound ports, zero live upstream SearXNG dependency.
- [x] **TEST-03**: The module-level `client = SearXNGClient(settings)` pattern is refactored so each test can construct a fresh `SearXNGClient` against its own event loop without triggering `RuntimeError: Event loop is closed`.
- [x] **TEST-04**: Auth middleware tests cover: missing `Authorization` → 401; wrong token → 401; correct token → pass; `/healthz` → unauthenticated bypass; `Bearer`/`bearer`/`BEARER` scheme variants → all accepted; `Basic xxx` scheme → 401.
- [x] **TEST-05**: `SearXNGClient.search()` tests cover: happy path; 2×503 then 200 → retry succeeds; 3×503 → raises; 4xx → never retried; `ConnectError` → retry; request duration > total budget → raises `TimeoutError` in ~budget seconds (all via `respx`).
- [x] **TEST-06**: `SearXNGClient.config()` and `SearXNGClient.probe()` have equivalent happy/failure coverage.
- [x] **TEST-07**: Negative-scope guardrail tests assert that `enabled_plugins`, `autocomplete`, `image_proxy`, and `theme` are **not** accepted parameters on the `search` tool.
- [x] **TEST-08**: A subprocess-based test invokes `python -m mcp_searxng --stdio` and asserts that stdout contains only well-framed JSON-RPC messages (no log pollution, no warnings, no tracebacks on stdout).
- [x] **TEST-09**: A test asserts the `SearXNGClient.aclose()` lifespan hook fires on shutdown (guards against SDK bug #1300 regression on version upgrades).

### SEC — Security hardening

- [x] **SEC-01**: `BearerAuthMiddleware` is rewritten as pure ASGI middleware (`async def __call__(self, scope, receive, send)`) — no `starlette.middleware.base.BaseHTTPMiddleware`.
- [x] **SEC-02**: Bearer scheme parsing is case-insensitive (`Bearer`, `bearer`, `BEARER` all accepted). Only the token portion is compared via `secrets.compare_digest`, never the whole header.
- [x] **SEC-03**: The server validates the `Origin` header against an `MCP_ALLOWED_ORIGINS` env var (comma-separated list or `*`). Requests with a mismatching `Origin` return 403. Requests with no `Origin` header are allowed (non-browser MCP clients).
- [x] **SEC-04**: `MCP_HOST` defaults to `127.0.0.1` in `Settings`. Docker Compose explicitly overrides to `0.0.0.0` via `.env`.
- [x] **SEC-05**: Per-IP rate limiting is applied to the MCP endpoint. `/healthz` and `/readyz` bypass the limiter. Default: `RATE_LIMIT_PER_MINUTE=60`, configurable via env.
- [x] **SEC-06**: Failed authentication attempts emit a structured `warning`-level log entry containing `client_ip` and a failure classification (`missing`, `malformed`, `wrong_token`, `origin_mismatch`). The presented token is **never** logged (not even a prefix).
- [x] **SEC-07**: The `search` tool's `query` parameter is capped at a configurable maximum length (default: 2048 chars). Over-cap queries are rejected with a clear error before any upstream call.
- [ ] **SEC-08**: `SearXNGClient`'s `httpx.AsyncClient` is configured with `follow_redirects=False` to prevent cross-host credential leakage on basic-auth upstreams.
- [x] **SEC-09**: The `search` tool's `language` parameter is validated against a regex pattern (or kept free-form and documented as "best effort" — choose one explicitly).
- [x] **SEC-10**: `X-Forwarded-For` is honored only when `MCP_FORWARDED_ALLOW_IPS` is explicitly set (defaults to empty); `uvicorn.run(..., proxy_headers=..., forwarded_allow_ips=...)` is wired accordingly so rate limiting keys on the real client IP behind a reverse proxy.

### REL — Reliability

- [ ] **REL-01**: `SearXNGClient` uses `httpx.Timeout(connect=5, read=15, write=5, pool=5)` (granular) instead of a single flat timeout. Each dimension is configurable via env vars.
- [ ] **REL-02**: `SearXNGClient.search()` / `.config()` / `.probe()` retry on `ConnectError`, `ReadTimeout`, `RemoteProtocolError`, and upstream 502/503/504 with bounded exponential backoff + jitter (via `stamina`). The retry policy **never** retries 4xx.
- [ ] **REL-03**: Every tool invocation is wrapped in a total-time budget (`SEARXNG_TOTAL_BUDGET`, default 30s) via `asyncio.wait_for(...)` so cumulative retry + upstream wall time stays below the MCP client's tool-call timeout.
- [x] **REL-04**: `SearXNGClient.aclose()` is invoked on graceful shutdown via a lifespan handler shared by the HTTP and stdio transports. The approach composes cleanly with FastMCP's hardcoded session-manager lifespan (or uses the uvicorn-server-level fallback if SDK bug #1300 manifests on the pinned version).
- [x] **REL-05**: A `/readyz` endpoint exists that performs a deep upstream reachability check via `SearXNGClient.probe()` with its own short timeout (not sharing the `SEARXNG_TOTAL_BUDGET`). It returns 200 when upstream is reachable, 503 otherwise.
- [x] **REL-06**: `/readyz` is **authenticated** (not bypassed). Rationale: it performs real upstream work and would be a DoS amplifier if unauthenticated. `/healthz` remains shallow and unauthenticated for orchestrator liveness probes.
- [x] **REL-07**: The `mcp[cli]` dependency is pinned to a tested version range with both a floor and an upper bound (e.g., `mcp[cli]>=1.2.0,<2.0.0`), verified by TEST-09.

### OBS — Observability

- [x] **OBS-01**: Logging is structured via `structlog`, with both JSON and console output formats selectable via `LOG_FORMAT=json|text`. JSON is the container default; console is the developer default.
- [x] **OBS-02**: Every request emits a structured access-log entry with `method`, `path`, `client_ip`, `status`, `duration_ms`, and `tool_name` (when the request targets a tool). Emitted by a pure-ASGI `RequestLogMiddleware` that sees the final response status even for 401 / 403 / 429 rejections.
- [x] **OBS-03**: The raw query string is logged at `DEBUG` only. At `INFO`, the search handler logs `query_len=N query_sha1=…` instead, so production operators can correlate requests without exposing user queries.
- [x] **OBS-04**: uvicorn access logs, httpx logs, `mcp` SDK logs, and application logs all route through a single `ProcessorFormatter` so every log line has the same schema.
- [x] **OBS-05**: The latent `basicConfig` call in `__main__.py` is replaced with an explicit `configure_logging(settings)` helper invoked before `build_app()`. `uvicorn.run(..., log_config=None)` is used so uvicorn's default dictConfig does not clobber the structlog handlers.

### TRANS — Transports

- [x] **TRANS-01**: The server supports an opt-in stdio transport entry point via `python -m mcp_searxng --stdio`. It shares the same `@mcp.tool()` registrations as the HTTP transport (single module-level `FastMCP` instance).
- [x] **TRANS-02**: In stdio mode, **all** logging goes to stderr. Stdout contains only JSON-RPC framing. `warnings.captureWarnings(True)` routes Python warnings to the logger. A CI test asserts this via subprocess.
- [x] **TRANS-03**: The stdio entry point reuses the same `SearXNGClient` lifespan as HTTP (open on start, close on stop).
- [x] **TRANS-04**: The README documents how to set `MCP_API_KEY` when running in stdio mode (where bearer auth is meaningless, but `Settings` still requires a value).

### DIST — Distribution (bundled compose + reproducible builds)

- [ ] **DIST-01**: `docker-compose.yml` bundles an upstream SearXNG service on an internal Docker bridge network (NOT host-published). Only the MCP server's port is exposed to the host.
- [ ] **DIST-02**: A `searxng/settings.yml` is shipped with the repo, pre-configured with `formats: [html, json]`, `limiter: false`, `public_instance: false`, and `secret_key: "${SEARXNG_SECRET_KEY}"`. Bind-mounted into the SearXNG container.
- [ ] **DIST-03**: `.env.example` documents `SEARXNG_SECRET_KEY` with generation instructions (`openssl rand -hex 32`). The README quick-start walks through generating the key.
- [ ] **DIST-04**: `docker-compose.yml` uses `depends_on: { searxng: { condition: service_healthy } }` with a `start_period: 60s` on the SearXNG healthcheck so the MCP server waits for SearXNG to be ready before starting.
- [ ] **DIST-05**: A `docker-compose.override.yml.example` is shipped showing how an advanced user can swap the bundled SearXNG for their own external instance without editing the main compose file.
- [ ] **DIST-06**: The MCP server's own healthcheck in `docker-compose.yml` probes `/readyz` with the bearer token injected from `MCP_API_KEY`.
- [ ] **DIST-07**: `uv.lock` is committed to the repo. The `Dockerfile` uses `uv sync --frozen --no-dev --compile-bytecode` for deterministic, cache-friendly builds.
- [ ] **DIST-08**: The `Dockerfile` pins the base image by digest (`FROM python:3.12-slim-bookworm@sha256:<digest>`). Dependabot or Renovate tracks the digest.
- [ ] **DIST-09**: A `.dockerignore` excludes `.env`, `.env.*`, `.claude/`, `.planning/`, `tests/`, `.git`, `__pycache__/`, `.ruff_cache/`, and `.pytest_cache/`.
- [ ] **DIST-10**: The container continues to run as non-root (`mcp`, UID 1001) after all refactors. `chown -R mcp:mcp /app/.venv` is applied where needed to fix multi-stage permission issues.

### CI — Continuous integration and release pipeline

- [x] **CI-01**: `.github/workflows/ci.yml` runs on every pull request and push to `main`. Steps: `ruff check`, `ruff format --check`, `pytest`, and `docker build` (smoke, no push). All steps are required to pass before merge.
- [x] **CI-02**: `.github/workflows/release.yml` runs on `push: tags: ['v*']` only. Builds a multi-arch image (`linux/amd64` on `ubuntu-24.04`, `linux/arm64` on `ubuntu-24.04-arm`) using GitHub's native arm64 runners — **not QEMU**. Merges per-arch digests into a single multi-arch manifest.
- [x] **CI-03**: The release workflow publishes to `ghcr.io/magnus919/mcp-searxng` with tags `X.Y.Z`, `X.Y`, `latest` (derived by `docker/metadata-action@v6` from the git tag). Push to `main` separately publishes `:main`.
- [x] **CI-04**: The release workflow declares minimum-necessary `permissions`: `contents: read`, `packages: write`, plus `id-token: write` and `attestations: write` for SBOM/provenance.
- [x] **CI-05**: After publish, the release workflow performs an anonymous `docker pull` of the new `:latest` tag on both arches and runs a smoke test (`docker run` the image and assert it starts and responds on `/healthz`).
- [x] **CI-06**: `.github/dependabot.yml` is configured to watch the `uv` (pip), `docker`, and `github-actions` ecosystems.
- [x] **CI-07**: A CI job runs the bundled `docker-compose.yml` end-to-end on every PR: generates the secrets, `docker compose up -d`, polls `/readyz` until healthy, invokes the `search` tool against the MCP endpoint, asserts a valid JSON response, tears down. Must complete within a single CI job.

### DOCS — Documentation and OSS hygiene

- [x] **DOCS-01**: The README's quick start gets a new user from `git clone` to a working `search` call in under 5 minutes using the bundled compose.
- [x] **DOCS-02**: The README contains a "Not affiliated with other `mcp-searxng` projects" section with links to `ihor-sokoliuk/mcp-searxng` and the unrelated PyPI `mcp-searxng` package, so users aren't confused.
- [x] **DOCS-03**: The README documents every env var in `.env.example` with its default value, purpose, and (where relevant) security implication.
- [x] **DOCS-04**: The README contains a **Threat Model** section describing: bearer token entropy expectations, DNS rebinding defense (Origin validation + host binding), reverse-proxy configuration, and the distinction between `/healthz` (public) and `/readyz` (authenticated).
- [x] **DOCS-05**: A `CHANGELOG.md` exists in Keep a Changelog format, with v0.1.0 populated at release time.
- [x] **DOCS-06**: A `SECURITY.md` exists describing the private vulnerability reporting process. GitHub's private vulnerability reporting feature is enabled in repo settings.
- [x] **DOCS-07**: The existing `CONTRIBUTING.md` is updated with the local dev loop: `uv sync`, `uv run ruff check`, `uv run ruff format`, `uv run pytest`, `docker compose up`.
- [x] **DOCS-08**: The `v0.1.0` git tag is pushed and the release workflow produces a multi-arch GHCR image that an anonymous user can `docker pull` and run. The GHCR package visibility is flipped to public (manual post-publish step documented in a release checklist).

## v2 Requirements

Acknowledged but deferred to the release after v1.

### OBS2 — Deeper observability

- **OBS2-01**: Optional Prometheus `/metrics` endpoint (opt-in via env var)
- **OBS2-02**: OpenTelemetry trace propagation for upstream SearXNG calls
- **OBS2-03**: Per-engine success/failure counters

### SEC2 — Advanced security

- **SEC2-01**: Optional OAuth / OIDC authentication mode
- **SEC2-02**: Multiple named API keys with per-key scopes and rotation
- **SEC2-03**: Redis-backed distributed rate limiting for multi-instance deployments

### TOOLS2 — Additional SearXNG endpoints as MCP tools

- **TOOLS2-01**: `autocomplete` tool wrapping SearXNG `/autocomplete`
- **TOOLS2-02**: `instance_stats` tool wrapping SearXNG `/stats`
- **TOOLS2-03**: Engine-error stats tool wrapping SearXNG `/stats/errors`

### PERF2 — Performance

- **PERF2-01**: TTL cache on `list_engines` / `/config` responses (currently uncached — every call hits upstream)
- **PERF2-02**: Optional HTTP caching on `/search` responses via `hishel` for repeat queries

### DIST2 — Additional distribution channels

- **DIST2-01**: Publish to a second container registry (Docker Hub mirror) — blocked by the name collision on Docker Hub
- **DIST2-02**: Helm chart for Kubernetes deployment
- **DIST2-03**: Systemd unit file for bare-metal installations

## Out of Scope

Explicitly excluded from both v1 and v2. Documented so scope doesn't creep back.

| Feature | Reason |
|---------|--------|
| Additional MCP tools beyond `search` + `list_engines` in v1 | PROJECT.md scoping decision: "Complete the search tool" was chosen over "Add more tools" to contain test surface |
| Alternative authentication in v1 (OAuth, mTLS, per-user tokens) | Bearer token is sufficient for the LAN / single-operator deployment model; expanding auth is a v2 discussion if external demand emerges |
| Query post-processing (custom ranking, dedup, result rewriting) | This server is a transparent wrapper; SearXNG already handles result assembly |
| Multi-upstream / federation | Single SearXNG per deployment; operators who need more run multiple instances |
| Web UI / admin panel | SearXNG already has a UI; this project is MCP-only |
| PyPI publishing | Name is taken by an unrelated `mcp-searxng` package; this project distributes as a container, not a Python package |
| Docker Hub publishing | Name is taken by `ihor-sokoliuk/mcp-searxng`; GHCR is the only supported registry for now |
| Persistent state / database | Intentionally stateless; no user data, no query history, no storage |
| TLS termination at the MCP server | Expected to sit behind a reverse proxy (Caddy / Traefik / Nginx) or on a trusted LAN |
| Config file beyond `.env` | Twelve-factor env-var configuration only; no YAML / TOML runtime config |
| `BaseHTTPMiddleware`-based middleware | Known deprecation + bug classes; pure-ASGI only going forward |
| QEMU-based multi-arch Docker builds | Native arm64 runners (`ubuntu-24.04-arm`) went GA in August 2025; QEMU is obsolete for this use case |
| Support for SearXNG `/search` params that are UI-only (`theme`, `locale`, `enabled_plugins`, `autocomplete`, `image_proxy`) | Verified against upstream source to have zero effect on the JSON response; exposing them would be misleading and grow the test surface |

## Traceability

Populated by roadmapper during roadmap creation. Each requirement maps to exactly one phase.

| Requirement | Phase | Status |
|-------------|-------|--------|
| SEARCH-01 | Phase 5 | Done (05-01) |
| SEARCH-02 | Phase 5 | Done (05-01) |
| SEARCH-03 | Phase 5 | Done (05-01) |
| TEST-01 | Phase 1 | Complete |
| TEST-02 | Phase 1 | Complete |
| TEST-03 | Phase 1 | Complete |
| TEST-04 | Phase 1 | Complete |
| TEST-05 | Phase 1 | Complete |
| TEST-06 | Phase 1 | Complete |
| TEST-07 | Phase 1 | Complete |
| TEST-08 | Phase 1 | Complete |
| TEST-09 | Phase 1 | Complete |
| SEC-01 | Phase 4 | Done (04-01) |
| SEC-02 | Phase 4 | Done (04-01) |
| SEC-03 | Phase 4 | Done (04-01) |
| SEC-04 | Phase 4 | Done (04-01) |
| SEC-05 | Phase 4 | Done (04-01) |
| SEC-06 | Phase 4 | Done (04-01) |
| SEC-07 | Phase 5 | Done (05-01) |
| SEC-08 | Phase 3 | Pending |
| SEC-09 | Phase 5 | Done (05-01) |
| SEC-10 | Phase 4 | Done (04-01) |
| REL-01 | Phase 3 | Pending |
| REL-02 | Phase 3 | Pending |
| REL-03 | Phase 3 | Pending |
| REL-04 | Phase 2 | Done (02-01) |
| REL-05 | Phase 4 | Done (04-01) |
| REL-06 | Phase 4 | Done (04-01) |
| REL-07 | Phase 2 | Done (02-01) |
| OBS-01 | Phase 2 | Done (02-01) |
| OBS-02 | Phase 4 | Done (04-01) |
| OBS-03 | Phase 2 | Done (02-01) |
| OBS-04 | Phase 2 | Done (02-01) |
| OBS-05 | Phase 2 | Done (02-01) |
| TRANS-01 | Phase 5 | Done (05-01) |
| TRANS-02 | Phase 5 | Done (05-01) |
| TRANS-03 | Phase 5 | Done (05-01) |
| TRANS-04 | Phase 7 | Complete |
| DIST-01 | Phase 6 | Pending |
| DIST-02 | Phase 6 | Pending |
| DIST-03 | Phase 6 | Pending |
| DIST-04 | Phase 6 | Pending |
| DIST-05 | Phase 6 | Pending |
| DIST-06 | Phase 6 | Pending |
| DIST-07 | Phase 6 | Pending |
| DIST-08 | Phase 6 | Pending |
| DIST-09 | Phase 6 | Pending |
| DIST-10 | Phase 6 | Pending |
| CI-01 | Phase 7 | Done (07-01) |
| CI-02 | Phase 7 | Done (07-01) |
| CI-03 | Phase 7 | Done (07-01) |
| CI-04 | Phase 7 | Done (07-01) |
| CI-05 | Phase 7 | Done (07-01) |
| CI-06 | Phase 7 | Done (07-01) |
| CI-07 | Phase 7 | Done (07-01) |
| DOCS-01 | Phase 7 | Complete |
| DOCS-02 | Phase 7 | Complete |
| DOCS-03 | Phase 7 | Complete |
| DOCS-04 | Phase 7 | Complete |
| DOCS-05 | Phase 7 | Complete |
| DOCS-06 | Phase 7 | Complete |
| DOCS-07 | Phase 7 | Complete |
| DOCS-08 | Phase 7 | Complete |

**Coverage:**
- v1 requirements: 63 total
- Mapped to phases: 63
- Unmapped: 0

---
*Requirements defined: 2026-04-10*
*Last updated: 2026-04-10 after roadmap creation (traceability populated)*
