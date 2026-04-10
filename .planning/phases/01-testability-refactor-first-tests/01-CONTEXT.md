# Phase 1: Testability Refactor + First Tests - Context

**Gathered:** 2026-04-10
**Status:** Ready for planning

<domain>
## Phase Boundary

Refactor the module-level singleton pattern in `server.py` so the server is testable in isolation, then establish the full pytest + respx + httpx.ASGITransport test harness covering auth middleware, SearXNGClient methods, and tool handlers — all without live network or bound ports.

</domain>

<decisions>
## Implementation Decisions

### Refactor Strategy
- **D-01:** Use lazy initialization (`get_settings()` / `get_client()` with module-level `_settings` / `_client` caching) to replace the import-time singleton pattern. Tests reset these to `None` and inject test values.
- **D-02:** The `FastMCP` instance (`mcp`) stays at module scope. It doesn't depend on env vars for construction — `@mcp.tool()` decorators continue to fire at import time. Only `settings` and `client` become lazy.
- **D-03:** `build_app()` signature stays the same. It calls `get_settings()` / `get_client()` internally. Production code path is unchanged.

### Test Isolation
- **D-04:** Per-test app fixture (function-scoped). Each test resets `_settings`/`_client` to `None`, injects a test `Settings` with dummy values, calls `build_app()`, and yields an `httpx.AsyncClient(transport=ASGITransport(app))`. Teardown resets globals back to `None`.
- **D-05:** pytest-asyncio in `auto` mode with function-scoped event loops. Every async test gets its own loop. Set via `asyncio_mode = "auto"` in `pyproject.toml`.

### Negative Guardrails
- **D-06:** Rely on FastMCP's schema validation to reject forbidden params (`enabled_plugins`, `autocomplete`, `image_proxy`, `theme`). Tests assert that sending these extra params via JSON-RPC returns an error. No application-level validation code added — the type hints on the tool signature are the guard.

### Future-Phase Test Stubs
- **D-07:** TEST-08 (stdio stdout cleanliness) is written as a `pytest.mark.skip` stub with reason `"--stdio not implemented until Phase 5"`. The test skeleton documents the contract and will be unskipped when TRANS-01 lands.
- **D-08:** TEST-09 (SearXNGClient.aclose() lifespan hook) is written as a `pytest.mark.skip` stub with reason `"lifespan not wired until Phase 2"`. Phase 2 unskips it when REL-04 is delivered.

### Claude's Discretion
- Test file organization (how many files, naming) — follow the layout suggested in `.planning/codebase/TESTING.md` unless a better split emerges during implementation
- Exact conftest.py fixture structure — Claude decides the practical fixture hierarchy
- Whether to use `respx` route patterns or side effects for mocking upstream SearXNG responses
- Test naming conventions — follow pytest conventions (`test_<what>_<condition>_<expected>` or similar)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Codebase Maps
- `.planning/codebase/TESTING.md` — Recommended test stack, priority order, suggested layout, coverage goals
- `.planning/codebase/CONVENTIONS.md` — Module layout, MCP tool registration conventions, HTTP client pattern
- `.planning/codebase/CONCERNS.md` — Production gaps being addressed (no tests, no CI)

### Source Files (refactor targets)
- `src/mcp_searxng/server.py` — Module-level singletons (lines 20-21), BearerAuthMiddleware, build_app(), tool registrations
- `src/mcp_searxng/config.py` — Settings class with required fields
- `src/mcp_searxng/searxng_client.py` — SearXNGClient with search() and config() methods
- `src/mcp_searxng/__main__.py` — Uvicorn entry point (imports from server)

### Requirements
- `.planning/REQUIREMENTS.md` §TEST — TEST-01 through TEST-09

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `BearerAuthMiddleware` already takes `api_key` as a constructor kwarg — testable in isolation without refactoring
- `SearXNGClient.__init__` takes a `Settings` instance — already injectable
- `build_app()` exists as the ASGI app factory — natural test entry point

### Established Patterns
- All tool functions are `async` — aligns with pytest-asyncio
- `response.raise_for_status()` on every upstream call — tests can assert `httpx.HTTPStatusError` propagation
- `Literal` type hints on tool params — FastMCP validates these at the schema layer

### Integration Points
- `pyproject.toml` needs `[project.optional-dependencies].dev` updated with pytest, pytest-asyncio, respx
- `pyproject.toml` needs `[tool.pytest.ini_options]` section added
- `server.py` lines 20-21 are the primary refactor target (replace direct instantiation with lazy init)

</code_context>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 01-testability-refactor-first-tests*
*Context gathered: 2026-04-10*
