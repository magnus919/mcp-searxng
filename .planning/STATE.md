---
gsd_state_version: 1.0
milestone: v0.1.0
milestone_name: milestone
status: executing
last_updated: "2026-04-10T16:18:00Z"
progress:
  total_phases: 7
  completed_phases: 0
  total_plans: 3
  completed_plans: 2
  percent: 67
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
**Phase:** 1 (Testability Refactor + First Tests)
**Plan:** 3 of 3
**Status:** Executing

```
Phase: [1][ ][ ][ ][ ][ ][ ] 1/7
Plan:  [X][X][ ] 2/3
```

## Performance Metrics

| Metric | Value |
|--------|-------|
| Plans completed | 2 |
| Plans failed | 0 |
| Phases completed | 0/7 |
| Requirements delivered | 0/63 |
| Research phases needed | 3 (Phases 2, 4, 6) |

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

**Last session:** 2026-04-10T16:24:00Z
**What happened:** Executed Plan 01-02: fixed BearerAuthMiddleware case-insensitive Bearer scheme, wrote 10 auth middleware tests, 7 SearXNGClient tests + 7 skip stubs, 2 tool guardrail tests. Full suite: 20 passed, 7 skipped.
**Next step:** Execute Plan 01-03 (TEST-08 and TEST-09 skip stubs, full suite verification)
**Open threads:** None

---
*Last updated: 2026-04-10 after 01-02 execution*
