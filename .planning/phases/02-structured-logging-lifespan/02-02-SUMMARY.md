---
phase: 02-structured-logging-lifespan
plan: 02
subsystem: tests
tags: [testing, structlog, lifespan, observability, pytest]
dependency_graph:
  requires: [structured-logging, lifespan-shutdown, query-privacy]
  provides: [logging-tests, lifespan-test, structlog-reset-fixture]
  affects: [tests/conftest.py, tests/test_stubs.py, tests/test_logging.py]
tech_stack:
  added: [pytest-timeout>=2.3]
  patterns: [structlog-reset-autouse, ASGI-lifespan-protocol-test, ProcessorFormatter-capture]
key_files:
  created:
    - tests/test_logging.py
  modified:
    - tests/conftest.py
    - tests/test_stubs.py
    - pyproject.toml
    - uv.lock
decisions:
  - "Added pytest-timeout dev dependency to support --timeout flag in test verification commands"
  - "structlog reset_defaults() autouse fixture prevents cached-logger leakage between tests"
  - "TEST-09 uses raw ASGI lifespan protocol (scope/receive/send) to verify aclose() without httpx transport"
metrics:
  duration: "2m 1s"
  completed: "2026-04-10T17:01:18Z"
  tasks_completed: 2
  tasks_total: 2
  files_changed: 5
  tests_passed: 27
  tests_skipped: 8
---

# Phase 02 Plan 02: Structured Logging + Lifespan Tests Summary

7 new tests covering JSON/text log format, query privacy at INFO/DEBUG, stdlib logger routing through ProcessorFormatter, mcp version pin, and ASGI lifespan aclose() verification

## What Was Done

### Task 1: Unskip TEST-09 + conftest update (f27d4c0)

- Added `import structlog` to `tests/conftest.py`
- Added `_reset_structlog` autouse fixture that calls `structlog.reset_defaults()` after each test to prevent cached-logger leakage between tests
- Unskipped `test_aclose_fires_on_shutdown` (TEST-09) in `tests/test_stubs.py`:
  - Made async, added `test_settings` fixture parameter
  - Implements raw ASGI lifespan protocol test (scope/receive/send pattern)
  - Mocks `client.aclose` with `AsyncMock`, verifies it is awaited once after lifespan shutdown
  - Cleans up server module state (`_settings`, `_client`) after test

### Task 2: Create tests/test_logging.py (f27d4c0)

Created 6 structured logging tests:

1. **test_json_format** (OBS-01): Verifies `LOG_FORMAT=json` produces valid NDJSON with `event`, `query_len`, `query_sha1`, `timestamp`, and `level` keys
2. **test_text_format** (OBS-01): Verifies `LOG_FORMAT=text` produces non-JSON console output containing event name and key-value pairs
3. **test_query_privacy_info_level** (OBS-03): Verifies `query_sha1` present and raw `query` absent at INFO level
4. **test_query_privacy_debug_level** (OBS-03): Verifies raw `query` present at DEBUG level
5. **test_stdlib_logger_routes_through_formatter** (OBS-04): Verifies stdlib loggers (e.g., `uvicorn.error`) produce JSON through ProcessorFormatter with `logger` key
6. **test_mcp_version_pin** (REL-07): Verifies `mcp[cli]>=1.2.0,<2.0.0` constraint exists in `pyproject.toml`

Helper function `_capture_log_output` configures structlog, replaces root handler with StringIO capture, and returns formatted output for assertion.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added pytest-timeout dev dependency**
- **Found during:** Task 2 verification setup
- **Issue:** `--timeout=30` flag in verification commands requires `pytest-timeout` package, which was not in dev dependencies
- **Fix:** Added `"pytest-timeout>=2.3"` to `[project.optional-dependencies] dev` in `pyproject.toml`, ran `uv sync --extra dev`
- **Files modified:** `pyproject.toml`, `uv.lock`
- **Commit:** f27d4c0

## Decisions Made

1. **pytest-timeout added**: Required for `--timeout=30` enforcement in test commands. Prevents hung tests from blocking CI.
2. **structlog reset autouse fixture**: Applied globally (autouse) so every test in the suite gets clean structlog state, not just logging tests.
3. **Raw ASGI protocol for TEST-09**: Tests lifespan shutdown directly via scope/receive/send pattern rather than httpx ASGITransport, which avoids needing a full HTTP request/response cycle.

## Verification Results

- `uv run ruff check tests/test_logging.py tests/test_stubs.py tests/conftest.py` -- zero warnings
- `uv run ruff format tests/` -- all formatted (1 file reformatted by ruff)
- `uv run pytest tests/test_logging.py tests/test_stubs.py -x -v --timeout=30` -- 7 passed, 1 skipped
- `uv run pytest tests/ -v --timeout=30` -- 27 passed, 8 skipped (full suite green)

## Self-Check: PASSED

All 5 created/modified files verified present on disk. Commit hash f27d4c0 verified in git log.
