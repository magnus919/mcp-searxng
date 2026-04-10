---
phase: 05-search-tool-input-hardening-stdio
plan: 01
subsystem: search-tool, config, transport
tags: [search-features, input-validation, stdio, lifespan]
dependency_graph:
  requires: [01-01, 02-01, 04-01]
  provides: [search-tool-week, search-tool-timeout-limit, query-length-validation, language-validation, stdio-transport]
  affects: [05-02]
tech_stack:
  added: []
  patterns: [argparse-cli, regex-validation, asyncio-run-stdio]
key_files:
  created: []
  modified:
    - src/mcp_searxng/server.py
    - src/mcp_searxng/config.py
    - src/mcp_searxng/__main__.py
    - src/mcp_searxng/logging.py
    - .env.example
decisions:
  - "Compiled regex _LANGUAGE_RE at module scope for performance (not per-call)"
  - "configure_logging stream param defaults to sys.stderr via `stream or sys.stderr` (explicit fallback)"
  - "asyncio.run(_run_stdio()) used instead of anyio.run since we call run_stdio_async() directly"
  - "warnings.captureWarnings(True) in stdio mode routes all Python warnings through logging to stderr"
metrics:
  duration_seconds: 1654
  completed: "2026-04-10T22:57:00Z"
  tasks_completed: 2
  tasks_total: 2
  files_modified: 5
  tests_passing: 63
  tests_skipped: 1
---

# Phase 5 Plan 01: Search Tool Features, Input Validation, and stdio Transport Summary

Search tool completed with time_range="week", timeout_limit parameter, 8-key docstring, query length cap (2048 default), language regex validation, and --stdio entry point with lifespan + stderr-only logging.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Search tool feature completion + input hardening | b8e1490 | server.py, config.py, .env.example |
| 2 | stdio transport entry point with lifespan and stderr logging | 76b3a90 | __main__.py, logging.py |

## Changes Made

### Task 1: Search Tool Features + Input Hardening

**server.py:**
- Added `"week"` to `time_range` Literal type (SEARCH-01)
- Added `timeout_limit: float | None = None` parameter to search tool (SEARCH-02)
- Updated docstring to document all 8 response keys (added `query`) and inline syntax (`!bang`, `!!bang`, `:lang`, `<N`) (SEARCH-03)
- Added `import re` and module-scope `_LANGUAGE_RE` compiled regex
- Added query length validation at top of function body, before logging (SEC-07)
- Added language parameter regex validation after query length check (SEC-09)
- Passed `timeout_limit` through to `get_client().search()` call

**config.py:**
- Added `query_max_length: int = Field(default=2048, ...)` in MCP server section after `mcp_forwarded_allow_ips` (SEC-07)

**.env.example:**
- Added `QUERY_MAX_LENGTH` documentation with commented-out default

### Task 2: stdio Transport Entry Point

**__main__.py:**
- Complete rewrite with argparse `--stdio` flag (TRANS-01)
- stdio mode: `configure_logging(s, stream=sys.stderr)` for stderr-only logging (TRANS-02)
- stdio mode: `warnings.captureWarnings(True)` to prevent stdout pollution
- stdio mode: `asyncio.run(_run_stdio())` where `_run_stdio` wraps `mcp.run_stdio_async()` inside `_lifespan_cm()` (TRANS-03)
- HTTP mode: unchanged behavior, same proxy header support

**logging.py:**
- Added `stream: TextIO | None = None` keyword parameter to `configure_logging()`
- Handler creation uses `stream or sys.stderr` for explicit stderr default
- Added `import sys` and `from typing import TextIO`

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Results

All 4 plan-level verifications passed:
1. Tool signature: `time_range` includes `week`, `timeout_limit` parameter exists
2. Config field: `query_max_length` defaults to 2048
3. CLI help: `--stdio` flag appears in `python -m mcp_searxng --help`
4. Ruff: lint and format checks pass on all source files

Test suite: 63 passed, 1 skipped (TEST-08 stdio subprocess test -- will be unskipped in Plan 02).

## Decisions Made

1. **Compiled regex at module scope**: `_LANGUAGE_RE = re.compile(...)` placed after logger definition for single compilation, not per-call overhead.
2. **asyncio.run for stdio**: Used `asyncio.run(_run_stdio())` directly since the SDK's sync `mcp.run()` wrapper uses `anyio.run` internally -- calling the async method directly avoids double event loop creation.
3. **Stream parameter design**: `configure_logging(stream=...)` defaults to `None` with `stream or sys.stderr` fallback, maintaining backward compatibility while making stdio intent explicit.
4. **Validation ordering**: Query length checked first (fast integer comparison), then language regex (only runs if language is not None), both before any logging or upstream call.

## Self-Check: PASSED

- All 5 modified files exist on disk
- Commit b8e1490 (Task 1) found in git log
- Commit 76b3a90 (Task 2) found in git log
