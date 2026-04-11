---
phase: 05-search-tool-input-hardening-stdio
plan: 02
subsystem: tests
tags: [search-validation, stdio-test, input-hardening, tdd]
dependency_graph:
  requires: [05-01]
  provides: [search-feature-tests, validation-tests, stdio-subprocess-test]
  affects: []
tech_stack:
  added: []
  patterns: [respx-mock, parametrize, subprocess-test]
key_files:
  created:
    - tests/test_search_validation.py
  modified:
    - tests/test_tools.py
    - tests/test_stubs.py
    - src/mcp_searxng/__main__.py
    - tests/test_readyz.py
    - tests/test_searxng_client.py
decisions:
  - "stamina.set_testing(True) in validation test helper to disable retries during search feature tests"
  - "subprocess.Popen with communicate(timeout=15) for stdio test -- simple and reliable"
  - "SEARXNG_BASE_URL set to unreachable localhost:9999 in stdio test -- only initialize handshake tested, no upstream needed"
metrics:
  duration_seconds: 360
  completed: "2026-04-10T23:30:00Z"
  tasks_completed: 2
  tasks_total: 2
  files_modified: 6
  tests_passing: 79
  tests_skipped: 0
---

# Phase 5 Plan 02: Search Feature, Validation, and stdio Subprocess Tests Summary

Comprehensive test coverage for all Phase 5 production code: time_range="week" and timeout_limit pass-through, query length validation (default + custom max), language regex validation (valid codes + injection attempts), and unskipped TEST-08 verifying stdio stdout is JSON-RPC only.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Search feature tests + input validation tests + EXPECTED_PARAMS | aea168e | tests/test_tools.py, tests/test_search_validation.py |
| 2 | Unskip TEST-08 stdio subprocess test + full suite verification | bee8d43 | tests/test_stubs.py, src/mcp_searxng/__main__.py, tests/test_readyz.py, tests/test_searxng_client.py |

## Changes Made

### Task 1: Search Feature + Validation Tests

**tests/test_tools.py:**
- Added `"timeout_limit"` to `EXPECTED_PARAMS` set (D-14)

**tests/test_search_validation.py (new):**
- `test_time_range_week_accepted` -- respx mock verifies time_range=week passes through to upstream (SEARCH-01)
- `test_timeout_limit_passed_to_upstream` -- respx mock verifies timeout_limit=5.0 appears in upstream query params (SEARCH-02)
- `test_query_exceeding_default_max_length_rejected` -- 2049-char query raises ValueError (SEC-07)
- `test_query_at_exact_max_length_accepted` -- 2048-char query succeeds (SEC-07 boundary)
- `test_custom_query_max_length_rejects` -- custom max=10 rejects 11-char query (SEC-07)
- `test_custom_query_max_length_accepts` -- custom max=10 accepts 10-char query (SEC-07)
- `test_language_valid_codes_accepted[en|en-US|auto|zh-Hans]` -- parametrized, 4 valid patterns pass (SEC-09)
- `test_language_invalid_codes_rejected[../../etc|e|en 1; DROP TABLE|123|]` -- parametrized, 5 injection/malformed patterns rejected (SEC-09)

### Task 2: Unskip TEST-08 + Bug Fix

**tests/test_stubs.py:**
- Removed `@pytest.mark.skip` decorator from `test_stdio_stdout_contains_only_jsonrpc`
- Implemented real subprocess test: starts `python -m mcp_searxng --stdio`, sends MCP initialize + initialized notification, verifies every stdout line is valid JSON-RPC, asserts at least 1 response received
- Updated module docstring to reflect stubs are now implemented

**src/mcp_searxng/__main__.py:**
- Fixed `warnings.captureWarnings(True)` -> `logging.captureWarnings(True)` (the function lives on the `logging` module, not `warnings`)
- Changed `import warnings` to `import logging` (was already importing `logging` indirectly; now explicit)

**tests/test_readyz.py, tests/test_searxng_client.py:**
- Ruff formatting cleanup (line wrapping normalization)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed warnings.captureWarnings AttributeError in __main__.py**
- **Found during:** Task 2
- **Issue:** `warnings.captureWarnings(True)` raises `AttributeError` because `captureWarnings` is a function on the `logging` module, not `warnings`. This prevented `--stdio` from starting at all, causing TEST-08 to get zero stdout output.
- **Fix:** Changed to `logging.captureWarnings(True)` and updated the import statement.
- **Files modified:** `src/mcp_searxng/__main__.py`
- **Commit:** bee8d43

## Verification Results

All 4 plan-level verifications passed:
1. `uv run pytest tests/test_tools.py -v --timeout=30` -- EXPECTED_PARAMS updated, all 3 tool tests pass
2. `uv run pytest tests/test_search_validation.py -v --timeout=30` -- all 15 validation tests pass
3. `uv run pytest tests/test_stubs.py::test_stdio_stdout_contains_only_jsonrpc -v --timeout=30` -- TEST-08 passes (unskipped)
4. `uv run pytest --timeout=30` -- full suite: 79 passed, 0 skipped, 0 failures

## Decisions Made

1. **stamina.set_testing(True) in validation helpers**: Disables retry machinery so search feature tests run fast without needing to configure retry counts.
2. **subprocess.Popen with communicate(timeout=15)**: Simplest reliable approach for stdio test -- sends stdin payload, captures all output, respects timeout.
3. **Unreachable SEARXNG_BASE_URL in stdio test**: Set to `http://localhost:9999` since only the MCP initialize handshake is tested, no upstream search call needed.

## Self-Check: PASSED

- All 4 key files exist on disk
- Commit aea168e (Task 1) found in git log
- Commit bee8d43 (Task 2) found in git log
