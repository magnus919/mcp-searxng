---
gsd_state_version: 1.0
milestone: v0.1.0
milestone_name: milestone
status: executing
last_updated: "2026-04-10T23:30:00Z"
progress:
  total_phases: 7
  completed_phases: 5
  total_plans: 7
  completed_plans: 9
  percent: 100
---

# State: mcp-searxng

## Project Reference

**Core value:** An AI agent gets safe, complete access to a SearXNG instance through MCP, and a Docker/Linux operator can stand the whole thing up with `docker compose up` -- no Python experience required.

**Current focus:** Production hardening and first public GHCR release (v1 milestone).

**Key files:**

- `.planning/PROJECT.md` -- project definition, constraints, key decisions
- `.planning/REQUIREMENTS.md` -- 63 v1 requirements with traceability
- `.planning/ROADMAP.md` -- 7-phase roadmap with success criteria
- `.planning/research/SUMMARY.md` -- research synthesis with pitfalls and stack choices

## Current Position

**Milestone:** v1
**Phase:** 5 (in progress)
**Plan:** 2 of 2 complete
**Status:** Phase 5 complete, ready for Phase 6

```
Phase: [X][X][X][X][X][ ][ ] 5/7
Plan:  [X][X] 2/2
```

## Performance Metrics

| Metric | Value |
|--------|-------|
| Plans completed | 11 |
| Plans failed | 0 |
| Phases completed | 5/7 |
| Requirements delivered | 29/63 |
| Research phases needed | 2 (Phases 4, 6) |

## Accumulated Context

### Decisions Made

- Keep the name `mcp-searxng` (GHCR namespace avoids collision)
- Bundled SearXNG compose is a v1 must-have
- v1 is production-ready before publishing (not "tests + CI only")
- Pure-ASGI middleware rewrite (no BaseHTTPMiddleware)
- Native arm64 GitHub runners (not QEMU) for multi-arch builds
- Features work (SEARCH-01..03) folded into input hardening phase, not standalone
- Used raise_app_exceptions=False on ASGITransport for auth-pass tests (MCP session manager not initialized in test)
- SearXNGClient created inside each @respx.mock test function so respx intercepts the httpx transport
- Tool guardrail tests use inspect.signature (FastMCP silently strips extra params)
- structlog ProcessorFormatter unifies all loggers (app, uvicorn, httpx) through one renderer
- Composed lifespan: _lifespan_cm outer, FastMCP session manager inner (httpx stays alive during MCP teardown)
- Query privacy: SHA1 prefix (12 chars) + length at INFO; raw query only at DEBUG
- structlog reset_defaults() autouse fixture prevents cached-logger leakage between tests
- TEST-09 uses raw ASGI lifespan protocol (scope/receive/send) to verify aclose() without httpx transport
- Added pytest-timeout dev dependency for test timeout enforcement
- stamina.retry_context (async iterator API) for runtime-configurable attempts
- _is_retryable predicate: ConnectError/ReadTimeout/RemoteProtocolError/502/503/504; never 4xx
- Total budget (asyncio.wait_for) in server.py tool functions, not client layer
- stamina.set_testing(True) disables retries entirely — only use reset fixture, not enable-on-start
- Replaced flat searxng_timeout with 4 granular timeout fields (connect/read/write/pool)
- Pure ASGI middleware pattern: __call__(self, scope, receive, send) with no BaseHTTPMiddleware inheritance
- TokenBucket rate limiter with 10K key prune threshold and 120s stale age
- MCP_HOST default changed to 127.0.0.1 (Docker overrides via .env)
- Middleware execution order: RequestLog -> Origin -> RateLimit -> BearerAuth -> app
- /readyz requires authentication (REL-06), /healthz does not
- Auth failure audit log classifies as missing/malformed/wrong_token/origin_mismatch without logging token material
- probe() uses hardcoded 5s timeout, single-shot (no retries via stamina)
- make_app factory fixture replaces srv._settings/_client for custom config per test
- structlog.testing.capture_logs() for all log assertion tests (auth audit, request log)
- Config tests pass _env_file=None to avoid .env interference
- Compiled regex _LANGUAGE_RE at module scope for single compilation, not per-call
- asyncio.run(_run_stdio()) for stdio mode (calling async method directly, not SDK sync wrapper)
- configure_logging stream param defaults to sys.stderr via `stream or sys.stderr`
- Query validation ordering: length check first (fast), then language regex (conditional)
- Fixed warnings.captureWarnings -> logging.captureWarnings (function lives on logging module, not warnings)
- stamina.set_testing(True) in validation test helpers to disable retries during search feature tests
- subprocess.Popen with communicate(timeout=15) for stdio subprocess test

### Key Technical Constraints

- Five-file package layout (config.py, searxng_client.py, server.py, __main__.py, logging.py)
- Starlette `BaseHTTPMiddleware` deprecation -- all middleware must be pure ASGI (Phase 4)
- SearXNG bundled compose has 3 independent failure modes (JSON disabled, secret_key tripwire, bot-detection limiter) -- all pre-configured in shipped settings.yml (Phase 6)

### Research Flags

- **Phase 4**: Pure-ASGI middleware pattern + slowapi/FastMCP integration spike
- **Phase 6**: SearXNG Docker image defaults verification

### TODOs

- (none yet)

### Blockers

- (none)

## Session Continuity

**Last session:** 2026-04-10T23:30:00Z
**What happened:** Executed Phase 5 Plan 02 (Tests): added 15 search validation tests (time_range, timeout_limit, query length, language injection), updated EXPECTED_PARAMS, unskipped TEST-08 stdio subprocess test, fixed captureWarnings bug in __main__.py. Full suite: 79 passed, 0 skipped. Phase 5 complete.
**Next step:** Execute Phase 6
**Open threads:** None

---
*Last updated: 2026-04-10 after 05-02 execution*
