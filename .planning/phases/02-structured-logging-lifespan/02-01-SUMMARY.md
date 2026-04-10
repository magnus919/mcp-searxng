---
phase: 02-structured-logging-lifespan
plan: 01
subsystem: logging, lifespan, config
tags: [structlog, observability, graceful-shutdown, privacy]
dependency_graph:
  requires: []
  provides: [structured-logging, lifespan-shutdown, query-privacy]
  affects: [server.py, __main__.py, config.py, logging.py]
tech_stack:
  added: [structlog>=25.4]
  patterns: [ProcessorFormatter, composed-lifespan, contextvars-logging]
key_files:
  created:
    - src/mcp_searxng/logging.py
  modified:
    - pyproject.toml
    - uv.lock
    - src/mcp_searxng/config.py
    - src/mcp_searxng/server.py
    - src/mcp_searxng/__main__.py
    - .env.example
decisions:
  - "structlog ProcessorFormatter unifies all loggers (app, uvicorn, httpx) through one renderer"
  - "Composed lifespan wraps _lifespan_cm around FastMCP session-manager lifespan via router.lifespan_context mutation"
  - "Query privacy: SHA1 prefix (12 chars) + length at INFO; raw query only at DEBUG"
  - "uvicorn access logs disabled (propagate=False) -- Phase 4 middleware will handle access logging"
metrics:
  duration: "2m 56s"
  completed: "2026-04-10T16:55:01Z"
  tasks_completed: 2
  tasks_total: 2
  files_changed: 7
  tests_passed: 20
  tests_skipped: 9
---

# Phase 02 Plan 01: Structured Logging + Lifespan Wiring Summary

structlog ProcessorFormatter with JSON/text toggle, composed ASGI lifespan for graceful httpx shutdown, and query privacy logging (SHA1 at INFO, raw at DEBUG)

## What Was Done

### Task 1: Dependencies, config field, logging module (5d9de2d)

- Pinned `mcp[cli]>=1.2.0,<2.0.0` (added ceiling per D-12)
- Added `structlog>=25.4` to dependencies
- Updated `uv.lock` with new dependency tree
- Added `log_format: Literal["json", "text"]` field to `Settings` with default `"text"`
- Created `src/mcp_searxng/logging.py` with `configure_logging(settings)`:
  - Shared processor chain (contextvars, log level, logger name, timestamper, etc.)
  - JSON renderer (`structlog.processors.JSONRenderer`) or console renderer based on `log_format`
  - `ProcessorFormatter` with `foreign_pre_chain` to unify stdlib loggers
  - Root logger handler replacement (clears defaults, adds structlog handler)
  - Uvicorn logger routing (error/main propagate through root, access disabled)
  - `_drop_color_message_key` processor to strip uvicorn ANSI duplicates
- Documented `LOG_FORMAT` in `.env.example`

### Task 2: Lifespan wiring, search logging privacy, __main__.py integration (7dc04ae)

- Switched `server.py` from `logging.getLogger` to `structlog.get_logger`
- Replaced raw query logging at INFO with privacy-preserving fields:
  - `query_len` (integer) and `query_sha1` (12-char hex prefix) at INFO
  - Full `query` string only at DEBUG level
- Added `_lifespan_cm` async context manager:
  - Startup: initializes `SearXNGClient` via `get_client()`, logs `server_startup`
  - Shutdown: calls `client.aclose()` to drain httpx connections, logs `server_shutdown`
- Rewrote `build_app()` to compose lifespans:
  - Captures `original_lifespan` from `app.router.lifespan_context` (FastMCP session manager)
  - Creates `composed` context manager: our `_lifespan_cm` wraps outside, FastMCP inside
  - Assigns composed lifespan back to `app.router.lifespan_context`
- Updated `__main__.py`:
  - Replaced `logging.basicConfig()` with `configure_logging(s)`
  - Added `log_config=None` to `uvicorn.run()` to prevent dictConfig clobbering

## Deviations from Plan

None -- plan executed exactly as written. Ruff auto-fixed two minor issues (import sort order, nested `with` combined into single `with` per SIM117 rule).

## Decisions Made

1. **ProcessorFormatter unification**: All loggers route through one structlog ProcessorFormatter. This means uvicorn, httpx, and application logs all share the same JSON/console schema.
2. **Composed lifespan ordering**: `_lifespan_cm` is outer (enters first, exits last), FastMCP session manager is inner. This keeps httpx alive during MCP session teardown.
3. **Query privacy via SHA1 prefix**: 12-character SHA1 hex prefix provides correlation capability without exposing query content. Not cryptographically significant but sufficient for log correlation.
4. **Access logs disabled**: `uvicorn.access` logger has `propagate=False` since Phase 4 will add a proper access-logging middleware.

## Verification Results

- `uv run ruff check .` -- zero warnings
- `uv run ruff format --check .` -- all formatted
- `uv run pytest tests/ -x -v` -- 20 passed, 9 skipped
- Import check: `from mcp_searxng.logging import configure_logging` -- OK
- `grep -c 'query=%r' src/mcp_searxng/server.py` -- 0 (no raw query at INFO)
- `grep 'query_sha1' src/mcp_searxng/server.py` -- match found
- `grep 'log_config=None' src/mcp_searxng/__main__.py` -- match found
- `grep '<2.0.0' pyproject.toml` -- match found

## Self-Check: PASSED

All 7 created/modified files verified present on disk. Both commit hashes (5d9de2d, 7dc04ae) verified in git log.
