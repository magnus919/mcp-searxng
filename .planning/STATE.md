---
gsd_state_version: 1.0
milestone: v0.1.0
milestone_name: milestone
status: executing
last_updated: "2026-04-10T17:01:18Z"
progress:
  total_phases: 7
  completed_phases: 2
  total_plans: 5
  completed_plans: 5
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
**Phase:** 3 (next)
**Plan:** 2 of 2 complete (Phase 2 done)
**Status:** Phase 2 complete, ready for Phase 3

```
Phase: [X][X][ ][ ][ ][ ][ ] 2/7
Plan:  [X][X] 2/2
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
| 02-02 duration | 2m 1s |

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

**Last session:** 2026-04-10T17:01:18Z
**What happened:** Executed Plan 02-02: unskipped TEST-09 (lifespan aclose verification), created 6 structured logging tests (JSON/text format, query privacy, stdlib routing, version pin), added structlog reset autouse fixture and pytest-timeout dev dependency. All 27 tests pass, 8 skipped. Phase 2 complete.
**Next step:** Execute Phase 3
**Open threads:** None

---
*Last updated: 2026-04-10 after 02-02 execution*
