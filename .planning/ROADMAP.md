# Roadmap: mcp-searxng

**Milestone:** v1 (production hardening + first public GHCR release)
**Granularity:** Standard (7 phases)
**Created:** 2026-04-10
**Coverage:** 63/63 v1 requirements mapped

## Phases

- [x] **Phase 1: Testability Refactor + First Tests** - Refactor module-level side effects and establish the pytest + respx + httpx.ASGITransport test harness with full auth and client coverage
- [x] **Phase 2: Structured Logging + Lifespan** - Wire structured logging (structlog, JSON/text toggle) and graceful shutdown (SearXNGClient.aclose via lifespan handler) so every downstream phase emits parseable logs from day one
- [x] **Phase 3: Client Hardening** - Add granular httpx timeouts, retry with bounded backoff (stamina), total-time budget, and disable follow_redirects so upstream failures are handled reliably
- [x] **Phase 4: Middleware Stack + Spec Compliance** - Rewrite auth as pure ASGI, add Origin validation, request logging middleware, rate limiting, /readyz deep health check, and structured auth-failure audit logging
- [x] **Phase 5: Search Tool Completion + Input Hardening + stdio** - Ship the three SEARCH feature changes, add query/language input validation, and wire the stdio transport entry point
- [x] **Phase 6: Distribution** - Bundle SearXNG into docker-compose.yml with shipped settings.yml, harden the Dockerfile with pinned digest + uv.lock + .dockerignore, and ship the override example
- [x] **Phase 7: CI, Documentation, and Release** - Stand up GitHub Actions CI + multi-arch GHCR release pipeline, write public-facing docs (README, CHANGELOG, SECURITY.md, CONTRIBUTING.md), and cut v0.1.0

## Phase Details

### Phase 1: Testability Refactor + First Tests
**Goal**: Every code change from this point forward can be verified by running `uv run pytest` against the full ASGI app in-process with zero network dependencies
**Depends on**: Nothing (first phase)
**Requirements**: TEST-01, TEST-02, TEST-03, TEST-04, TEST-05, TEST-06, TEST-07, TEST-08, TEST-09
**Success Criteria** (what must be TRUE):
  1. `uv run pytest` runs to completion with all tests passing; the test suite exercises auth middleware, SearXNGClient methods, and tool handlers without any live network calls or bound ports
  2. A fresh `SearXNGClient` can be constructed per test without triggering `RuntimeError: Event loop is closed` -- the module-level client singleton pattern is eliminated from the test path
  3. Tests assert that requests with missing, malformed, or wrong bearer tokens return 401, that `/healthz` bypasses auth, and that case variants of the `Bearer` scheme are all accepted
  4. Negative guardrail tests prove that `enabled_plugins`, `autocomplete`, `image_proxy`, and `theme` are rejected as parameters on the `search` tool
  5. A subprocess-based test confirms that `python -m mcp_searxng --stdio` emits only well-framed JSON-RPC on stdout (no log lines, no tracebacks)
**Plans:** 3 plans
Plans:
- [x] 01-01-PLAN.md -- Refactor server.py lazy init, update __main__.py, add test deps, create conftest.py
- [x] 01-02-PLAN.md -- Fix BearerAuthMiddleware case-insensitive scheme, write auth/client/tool tests
- [x] 01-03-PLAN.md -- Create TEST-08 and TEST-09 skip stubs, run full suite verification
**Research needed**: no
**UI hint**: no

### Phase 2: Structured Logging + Lifespan
**Goal**: Every log line emitted by the server, uvicorn, httpx, and the MCP SDK shares a single structured schema (JSON or console), and the SearXNGClient's httpx connections drain cleanly on shutdown
**Depends on**: Phase 1
**Requirements**: OBS-01, OBS-03, OBS-04, OBS-05, REL-04, REL-07
**Success Criteria** (what must be TRUE):
  1. Setting `LOG_FORMAT=json` produces newline-delimited JSON log entries from all loggers (application, uvicorn, httpx, mcp SDK) with a consistent schema; setting `LOG_FORMAT=text` produces human-readable console output
  2. At `INFO` level, the search handler logs `query_len=N query_sha1=...` instead of the raw query string; the raw query appears only at `DEBUG`
  3. On SIGTERM the server shuts down without httpx resource-leak warnings, and a test asserts that `SearXNGClient.aclose()` fires during the lifespan shutdown sequence
  4. The `mcp[cli]` dependency is pinned to a tested version range with both a floor and ceiling (e.g., `>=1.2.0,<2.0.0`)
**Plans:** 2 plans
Plans:
- [x] 02-01-PLAN.md -- Dependencies, config field, logging module, lifespan wiring, search privacy
- [x] 02-02-PLAN.md -- Lifespan and structured logging tests, full suite verification
**Research needed**: yes (SDK bug #1300 -- verify lifespan-on-startup behavior against the pinned mcp version before committing to the router.lifespan_context mutation path; document fallback to uvicorn-level shutdown)
**UI hint**: no

### Phase 3: Client Hardening
**Goal**: Transient upstream failures (DNS blips, brief 502s, SearXNG restarts) are retried automatically, while persistent failures and 4xx errors fail fast within a bounded time budget
**Depends on**: Phase 2
**Requirements**: REL-01, REL-02, REL-03, SEC-08
**Success Criteria** (what must be TRUE):
  1. `SearXNGClient` uses granular `httpx.Timeout(connect=5, read=15, write=5, pool=5)` with each dimension configurable via environment variables
  2. A respx test injects 2x503 then 200 and observes retry success; a test injects 3x503 and observes a raised exception; a test injects a 4xx and confirms it is never retried
  3. A test sets `SEARXNG_TOTAL_BUDGET` to a short value and injects a slow upstream, then asserts the call raises `TimeoutError` within approximately the budget duration (not the sum of per-attempt timeouts)
  4. `httpx.AsyncClient` is configured with `follow_redirects=False` so cross-host redirects cannot leak basic-auth credentials
**Plans:** 2 plans
Plans:
- [ ] 03-01-PLAN.md -- Add stamina dep, granular timeouts, retry logic, follow_redirects=False, total budget wrapping
- [ ] 03-02-PLAN.md -- Unskip retry stubs, add follow_redirects/timeout/budget tests, full suite verification
**Research needed**: no
**UI hint**: no

### Phase 4: Middleware Stack + Spec Compliance
**Goal**: The server's HTTP middleware stack is pure ASGI (no BaseHTTPMiddleware), validates the Origin header per the MCP spec, rate-limits per IP, logs every request with its final status, exposes an authenticated /readyz deep health check, and emits structured audit entries for auth failures
**Depends on**: Phase 3
**Requirements**: SEC-01, SEC-02, SEC-03, SEC-04, SEC-05, SEC-06, SEC-10, OBS-02, REL-05, REL-06
**Success Criteria** (what must be TRUE):
  1. `BearerAuthMiddleware` is a pure ASGI class (no `starlette.middleware.base.BaseHTTPMiddleware` import exists in the codebase) that accepts `Bearer`, `bearer`, and `BEARER` scheme variants via case-insensitive comparison, and returns 403 when a request carries an `Origin` header not in `MCP_ALLOWED_ORIGINS`
  2. Every HTTP request produces a structured log entry containing `method`, `path`, `client_ip`, `status`, and `duration_ms` -- including 401, 403, and 429 rejections -- emitted by a `RequestLogMiddleware` that sits outside the auth middleware
  3. After exceeding `RATE_LIMIT_PER_MINUTE` requests from a single IP, subsequent requests receive 429; `/healthz` and `/readyz` are never rate-limited
  4. `GET /readyz` with a valid bearer token returns 200 when upstream SearXNG is reachable, 503 when it is not; without a valid token it returns 401
  5. Failed authentication attempts emit a structured `warning`-level log entry with `client_ip` and a classification (`missing`, `malformed`, `wrong_token`, `origin_mismatch`) but never any token material
**Plans:** 2 plans
Plans:
- [x] 04-01-PLAN.md -- Config fields, SearXNGClient.probe(), pure ASGI middleware rewrite (BearerAuth, Origin, RateLimit, RequestLog), /readyz route, updated build_app() and __main__.py
- [x] 04-02-PLAN.md -- Comprehensive tests: config defaults, probe(), auth audit logs, origin validation, rate limiting, request logging, /readyz, full suite verification
**Research needed**: yes (pure-ASGI middleware pattern must be verified against the pinned Starlette version to confirm scope["type"]=="lifespan" pass-through does not interfere with FastMCP session manager; slowapi + FastMCP routing integration is MEDIUM confidence -- spike before committing, hand-rolled bucket is fallback)
**UI hint**: no

### Phase 5: Search Tool Completion + Input Hardening + stdio
**Goal**: The `search` tool faithfully wraps every user-facing SearXNG `/search` parameter, rejects invalid input before it reaches upstream, and the server supports an opt-in stdio transport that shares all tool registrations with HTTP
**Depends on**: Phase 1
**Requirements**: SEARCH-01, SEARCH-02, SEARCH-03, SEC-07, SEC-09, TRANS-01, TRANS-02, TRANS-03, TRANS-04
**Success Criteria** (what must be TRUE):
  1. The `search` tool accepts `time_range="week"` (previously rejected) and `timeout_limit: float` (new parameter), and its docstring documents all 8 SearXNG JSON response keys plus inline query syntax (`!bang`, `!!bang`, `:lang`, `<N`)
  2. A query exceeding `QUERY_MAX_LENGTH` (default 2048) is rejected with a clear error before any upstream call is made; the `language` parameter is validated against a defined pattern
  3. `python -m mcp_searxng --stdio` starts successfully, shares the same `@mcp.tool()` registrations as HTTP mode, uses the same lifespan for SearXNGClient, and routes all logging to stderr so stdout contains only JSON-RPC framing
  4. A subprocess test asserts stdout from stdio mode contains zero non-JSON-RPC lines (no log pollution, no Python warnings, no tracebacks)
**Plans:** 2 plans
Plans:
- [x] 05-01-PLAN.md -- Search tool features (time_range week, timeout_limit, docstring), input validation (query length, language regex), stdio entry point with lifespan + stderr logging
- [x] 05-02-PLAN.md -- Tests: search features, input validation, unskip TEST-08 stdio subprocess test, full suite verification
**Research needed**: no
**UI hint**: no

### Phase 6: Distribution
**Goal**: A new user can `git clone` the repo, generate secrets, run `docker compose up`, and have both SearXNG and the MCP server running end-to-end with a single command -- and the Docker image is reproducibly built from pinned dependencies
**Depends on**: Phase 4 (needs /readyz for compose healthcheck), Phase 3 (needs client retries to survive SearXNG startup delay)
**Requirements**: DIST-01, DIST-02, DIST-03, DIST-04, DIST-05, DIST-06, DIST-07, DIST-08, DIST-09, DIST-10
**Success Criteria** (what must be TRUE):
  1. `docker compose up -d` brings up both a SearXNG container (internal network, not host-published) and the MCP server, with `depends_on: condition: service_healthy` ensuring the MCP server waits for SearXNG readiness before starting
  2. The shipped `searxng/settings.yml` pre-configures `formats: [html, json]`, `limiter: false`, `public_instance: false`, and `secret_key: "${SEARXNG_SECRET_KEY}"` so JSON API calls succeed without operator intervention
  3. `uv.lock` is committed, the Dockerfile pins the base image by digest (`python:3.12-slim-bookworm@sha256:<digest>`), uses `uv sync --frozen --no-dev --compile-bytecode`, and a `.dockerignore` excludes `.env`, `.planning/`, `tests/`, `.git/`, and other non-runtime files
  4. The container runs as the non-root `mcp` user (UID 1001) after all build changes, and `docker-compose.override.yml.example` documents how to swap the bundled SearXNG for an external instance
  5. The MCP server's healthcheck in `docker-compose.yml` probes `/readyz` with the bearer token injected from `MCP_API_KEY`
**Plans:** 1 plan
Plans:
- [x] 06-01-PLAN.md -- Distribution files: Dockerfile hardening, docker-compose.yml with bundled SearXNG, searxng/settings.yml, .dockerignore, override example, .env.example update, content tests
**Research needed**: yes (verify current SearXNG Docker image defaults -- healthcheck endpoint, secret_key refusal behavior, limiter defaults, and bot-detection User-Agent classification -- against the pinned image digest at execution time)
**UI hint**: no

### Phase 7: CI, Documentation, and Release
**Goal**: Every push and PR is automatically linted, tested, and Docker-smoke-tested; semver git tags produce multi-arch GHCR images; public documentation enables a new user to go from zero to a working search query in under 5 minutes; and the v0.1.0 tag is pushed
**Depends on**: Phase 1 (tests), Phase 6 (reproducible builds + bundled compose)
**Requirements**: CI-01, CI-02, CI-03, CI-04, CI-05, CI-06, CI-07, DOCS-01, DOCS-02, DOCS-03, DOCS-04, DOCS-05, DOCS-06, DOCS-07, DOCS-08
**Success Criteria** (what must be TRUE):
  1. A pull request that fails `ruff check`, `ruff format --check`, `pytest`, or `docker build` is blocked from merging by the CI workflow
  2. Pushing a `v0.1.0` git tag triggers a release workflow that builds `linux/amd64` and `linux/arm64` images using native GitHub runners (not QEMU), publishes to `ghcr.io/magnus919/mcp-searxng` with tags `0.1.0`, `0.1`, and `latest`, and performs a post-publish anonymous pull smoke test on both architectures
  3. A CI job runs the bundled `docker-compose.yml` end-to-end: generates secrets, starts the stack, polls `/readyz`, invokes the `search` tool, asserts a valid JSON response, and tears down -- all within a single CI job
  4. The README's quick-start section enables a new user to go from `git clone` to a successful `search` tool call in under 5 minutes using the bundled compose, and includes an env var reference, threat model, and "Not affiliated with other mcp-searxng projects" note
  5. `CHANGELOG.md`, `SECURITY.md`, and an updated `CONTRIBUTING.md` exist, and `docker pull ghcr.io/magnus919/mcp-searxng:0.1.0` succeeds anonymously on both amd64 and arm64 after the GHCR package visibility is flipped to public
**Plans:** 2 plans
Plans:
- [x] 07-01-PLAN.md -- CI workflows (ci.yml, release.yml) and dependabot.yml
- [x] 07-02-PLAN.md -- Documentation (README, CHANGELOG, SECURITY.md, CONTRIBUTING.md) and release checklist
**Research needed**: no
**UI hint**: no

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Testability Refactor + First Tests | 3/3 | Complete | 2026-04-10 |
| 2. Structured Logging + Lifespan | 2/2 | Complete | 2026-04-10 |
| 3. Client Hardening | 2/2 | Complete | 2026-04-10 |
| 4. Middleware Stack + Spec Compliance | 2/2 | Complete | 2026-04-10 |
| 5. Search Tool Completion + Input Hardening + stdio | 2/2 | Complete | 2026-04-10 |
| 6. Distribution | 1/1 | Complete | 2026-04-11 |
| 7. CI, Documentation, and Release | 2/2 | Complete | 2026-04-11 |
