# Phase 5: Search Tool Completion + Input Hardening + stdio - Context

**Gathered:** 2026-04-11
**Status:** Ready for planning
**Mode:** auto

<domain>
## Phase Boundary

Ship the three SEARCH feature changes, add query/language input validation, and wire the stdio transport entry point.

**Requirements:** SEARCH-01, SEARCH-02, SEARCH-03, SEC-07, SEC-09, TRANS-01, TRANS-02, TRANS-03, TRANS-04

**Success Criteria (from ROADMAP.md):**
1. search tool accepts `time_range="week"` and `timeout_limit: float`, docstring documents all 8 response keys + inline syntax
2. Query exceeding QUERY_MAX_LENGTH (default 2048) rejected before upstream; language validated against pattern
3. `python -m mcp_searxng --stdio` starts, shares tools, uses same lifespan, all logging to stderr
4. Subprocess test asserts stdout contains zero non-JSON-RPC lines

</domain>

<decisions>
## Implementation Decisions

### SEARCH-01: time_range="week"
- **D-01:** Add `"week"` to the `time_range` Literal: `Literal["day", "week", "month", "year"]`

### SEARCH-02: timeout_limit parameter
- **D-02:** Add `timeout_limit: float | None = None` parameter to the search tool. Pass through to SearXNGClient.search() as a regular param (SearXNG accepts it as `timeout_limit`).

### SEARCH-03: Docstring updates
- **D-03:** Add `query` to the documented response keys (8th key). Document inline syntax: `!bang`, `!!bang`, `:lang`, `<N`.

### SEC-07: Query length cap
- **D-04:** Add `QUERY_MAX_LENGTH` env var (default 2048) to Settings. Validate in the search tool function BEFORE the upstream call. Raise a ValueError (which FastMCP surfaces as a tool error) if exceeded.

### SEC-09: Language validation
- **D-05:** Validate `language` against a regex pattern `^[a-zA-Z]{2}(-[a-zA-Z]{2,})?$|^auto$` (covers `en`, `en-US`, `auto`). Reject with clear error if invalid. Keep it permissive — warn-and-pass is acceptable too, but reject is safer.

### TRANS-01/02/03/04: stdio transport
- **D-06:** Add `--stdio` flag to `__main__.py` via `argparse`. When `--stdio` is passed, run `mcp.run(transport="stdio")` instead of uvicorn.
- **D-07:** In stdio mode, configure logging to stderr only (not stdout). Use `logging.StreamHandler(sys.stderr)` in configure_logging or a separate code path.
- **D-08:** The stdio path must use the same `_lifespan_cm` for SearXNGClient lifecycle. Wrap `mcp.run()` or use `mcp.run_stdio_async()` inside `async with _lifespan_cm()`.
- **D-09:** Suppress Python warnings on stdout: `warnings.captureWarnings(True)` routes warnings through the logging system (which goes to stderr).
- **D-10:** Document `MCP_API_KEY` in stdio context in README (Phase 7) — for now just note that Settings still requires it even in stdio mode.

### Config Fields
- **D-11:** New field: `query_max_length: int = Field(default=2048)`

### Test Strategy
- **D-12:** Unskip TEST-08 (stdio stdout cleanliness subprocess test)
- **D-13:** Add tests for time_range="week", timeout_limit, query length cap, language validation
- **D-14:** Update EXPECTED_PARAMS in test_tools.py to include timeout_limit

### Claude's Discretion
- Whether to use argparse or sys.argv directly for --stdio flag
- Exact language regex pattern
- Whether stdio test uses subprocess.run or asyncio.create_subprocess_exec

</decisions>

<deferred>
## Deferred Ideas
- timeout_limit capping at ≤ total_budget - epsilon (nice-to-have, not required for v1)
</deferred>

---

*Phase: 05-search-tool-input-hardening-stdio*
*Context gathered: 2026-04-11*
