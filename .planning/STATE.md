---
gsd_state_version: 1.0
milestone: v0.1.0
milestone_name: milestone
status: executing
last_updated: "2026-04-10T16:28:00Z"
progress:
  total_phases: 7
  completed_phases: 1
  total_plans: 3
  completed_plans: 3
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
**Phase:** 2 (Structured Logging + Lifespan)
**Plan:** 1 of 2 complete
**Status:** Executing Phase 2

```
Phase: [X][ ][ ][ ][ ][ ][ ] 1/7
Plan:  [X][ ] 1/2
```

## Performance Metrics

| Metric | Value |
|--------|-------|
| Plans completed | 4 |
| Plans failed | 0 |
| Phases completed | 1/7 |
| Requirements delivered | 9/63 |
| Research phases needed | 3 (Phases 2, 4, 6) |
| 02-01 duration | 2m 56s |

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

### Key Technical Constraints

- Four-file package layout is preserved (config.py, searxng_client.py, server.py, __main__.py)
- Module-level `client = SearXNGClient(settings)` pattern must be refactored for testability (Phase 1)
- SDK bug #1300 (lifespan doesn't fire on startup for streamable-http) -- needs research in Phase 2
- Starlette `BaseHTTPMiddleware` deprecation -- all middleware must be pure ASGI (Phase 4)
- SearXNG bundled compose has 3 independent failure modes (JSON disabled, secret_key tripwire, bot-detection limiter) -- all pre-configured in shipped settings.yml (Phase 6)

### Research Flags

- **Phase 2**: SDK bug #1300 lifespan behavior against pinned mcp version
- **Phase 4**: Pure-ASGI middleware pattern + slowapi/FastMCP integration spike
- **Phase 6**: SearXNG Docker image defaults verification

### TODOs

- (none yet)

### Blockers

- (none)

## Session Continuity

**Last session:** 2026-04-10T16:55:01Z
**What happened:** Executed Plan 02-01: added structlog dependency, LOG_FORMAT config field, logging.py module with ProcessorFormatter, composed ASGI lifespan for graceful httpx shutdown, query privacy logging (SHA1 at INFO, raw at DEBUG), and wired configure_logging in __main__.py. All 20 tests pass, 9 skipped.
**Next step:** Execute Plan 02-02 (structured logging tests)
**Open threads:** None

---
*Last updated: 2026-04-10 after 02-01 execution*
