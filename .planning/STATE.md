---
gsd_state_version: 1.0
milestone: v0.1.0
milestone_name: milestone
status: Phase not yet planned
last_updated: "2026-04-10T13:47:47.587Z"
progress:
  total_phases: 7
  completed_phases: 0
  total_plans: 0
  completed_plans: 0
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
**Plan:** Not started
**Status:** Phase not yet planned

```
Phase: [1][ ][ ][ ][ ][ ][ ] 1/7
Plan:  [ ][ ][ ][ ][ ] 0/?
```

## Performance Metrics

| Metric | Value |
|--------|-------|
| Plans completed | 0 |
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

**Last session:** 2026-04-10T13:47:47.585Z
**What happened:** Created 7-phase roadmap mapping all 63 v1 requirements. Phase structure derived from requirement categories and dependency analysis per research/SUMMARY.md build order.
**Next step:** Plan Phase 1 via `/gsd-plan-phase 1`
**Open threads:** None

---
*Last updated: 2026-04-10 after roadmap creation*
