---
phase: 01-testability-refactor-first-tests
plan: 02
subsystem: auth-middleware, searxng-client, tool-api
tags: [auth, testing, middleware, case-insensitive, respx, guardrails]
dependency_graph:
  requires: [lazy-init, test-fixtures, pytest-infra]
  provides: [auth-tests, client-tests, tool-guardrail-tests, case-insensitive-bearer]
  affects: [server.py]
tech_stack:
  added: []
  patterns: [respx-mock-per-test, ASGITransport-raise_app_exceptions, inspect-signature-guardrail]
key_files:
  created:
    - tests/test_auth_middleware.py
    - tests/test_searxng_client.py
    - tests/test_tools.py
  modified:
    - src/mcp_searxng/server.py
decisions:
  - "Used raise_app_exceptions=False on ASGITransport for auth-pass tests to avoid MCP session manager RuntimeError (lifespan not running in test)"
  - "SearXNGClient created inside each @respx.mock test function (not as fixture) so respx intercepts the httpx transport"
  - "Tool guardrail tests use inspect.signature rather than FastMCP schema because FastMCP silently strips extra params"
metrics:
  duration: "~3 minutes"
  completed: "2026-04-10T16:24:00Z"
  tasks_completed: 3
  tasks_total: 3
  files_created: 3
  files_modified: 1
---

# Phase 01 Plan 02: Auth Fix + Core Test Suite Summary

Fixed BearerAuthMiddleware to parse Bearer scheme case-insensitively (split header, compare scheme via .lower(), timing-safe token comparison via secrets.compare_digest); wrote 10 auth middleware tests, 7 SearXNGClient tests with 7 skip stubs for future retry/probe features, and 2 tool guardrail tests enforcing forbidden-param exclusion.

## Changes Made

### Task 1: Fix BearerAuthMiddleware + auth middleware tests

**server.py (BearerAuthMiddleware):**
- Changed `__init__` to store `self._expected_token = api_key` instead of `self._expected = f"Bearer {api_key}"`
- Changed `dispatch` to split the Authorization header with `split(" ", 1)`, compare scheme case-insensitively via `parts[0].lower() != "bearer"`, and compare token via `secrets.compare_digest(parts[1], self._expected_token)`
- This fixes the case-sensitivity bug where `bearer token` and `BEARER token` were rejected

**tests/test_auth_middleware.py (10 tests):**
- `test_healthz_no_auth_returns_200` -- GET /healthz with no auth returns 200 + {"status": "ok"}
- `test_healthz_wrong_token_still_returns_200` -- healthz bypass is unconditional
- `test_missing_auth_returns_401` -- no Authorization header returns 401 + WWW-Authenticate: Bearer
- `test_wrong_token_returns_401` -- wrong Bearer token returns 401
- `test_correct_token_passes` -- correct token passes auth (status != 401)
- `test_bearer_lowercase_accepted` -- "bearer" scheme accepted
- `test_bearer_uppercase_accepted` -- "BEARER" scheme accepted
- `test_basic_scheme_returns_401` -- "Basic" scheme rejected
- `test_empty_auth_header_returns_401` -- empty header rejected
- `test_bearer_no_space_returns_401` -- "Bearertoken" (no space) rejected

### Task 2: SearXNGClient tests

**tests/test_searxng_client.py (7 active + 7 skipped):**
- `test_search_happy_path` -- mocked 200, verifies parsed JSON and format=json in URL
- `test_search_none_params_dropped` -- None params not sent upstream
- `test_search_list_params_joined` -- list categories joined with commas
- `test_search_upstream_503_raises` -- mocked 503 raises HTTPStatusError
- `test_search_upstream_400_raises` -- mocked 400 raises HTTPStatusError
- `test_config_happy_path` -- mocked 200, verifies parsed JSON dict
- `test_config_upstream_500_raises` -- mocked 500 raises HTTPStatusError
- 5 retry skip stubs (Phase 3 REL-02)
- 2 probe skip stubs (Phase 4 REL-05)

### Task 3: Tool guardrail tests

**tests/test_tools.py (2 tests):**
- `test_search_signature_excludes_forbidden_params` -- asserts enabled_plugins, autocomplete, image_proxy, theme are NOT in search signature
- `test_search_signature_includes_expected_params` -- asserts query, categories, engines, language, pageno, time_range, safesearch ARE in search signature

## Verification Results

| Check | Result |
|-------|--------|
| `ruff check .` | All checks passed |
| `pytest tests/test_auth_middleware.py -v` | 10 passed |
| `pytest tests/test_searxng_client.py -v` | 7 passed, 7 skipped |
| `pytest tests/test_tools.py -v` | 2 passed |
| `pytest tests/ -v` | 20 passed, 7 skipped |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Used raise_app_exceptions=False for auth-pass tests**
- **Found during:** Task 1 test execution
- **Issue:** Tests that pass auth reach the MCP StreamableHTTPSessionManager which throws RuntimeError ("Task group is not initialized") because lifespan hasn't run in test mode. This exception propagates through ASGITransport and fails the test.
- **Fix:** Set `raise_app_exceptions=False` on ASGITransport for the 3 tests that expect auth to pass (correct_token, lowercase, uppercase). This converts the inner RuntimeError to a 500 status, and the test asserts `status_code != 401` which correctly verifies auth passed.
- **Files modified:** tests/test_auth_middleware.py

**2. [Rule 1 - Lint] Fixed line length in test_tools.py**
- **Found during:** Task 3 lint check
- **Issue:** EXPECTED_PARAMS set literal exceeded 100-char line length (E501)
- **Fix:** Reformatted to multi-line set literal via `ruff format`
- **Files modified:** tests/test_tools.py

## Decisions Made

1. **raise_app_exceptions=False for pass-through tests**: The MCP session manager requires a running lifespan (task group). Rather than adding lifespan management complexity to test fixtures, we set `raise_app_exceptions=False` on ASGITransport for the 3 tests that need auth to pass. This is the minimal approach that correctly tests the auth layer without coupling to MCP internals.
2. **Client created inside @respx.mock scope**: Per research Pitfall 6, SearXNGClient must be created within the respx mock scope so respx intercepts the httpx transport. Each test creates its own client instance.
3. **inspect.signature for guardrails**: FastMCP silently strips unknown params at the Pydantic validation layer, so the only real guardrail against accidentally exposing UI-only SearXNG params is the function signature itself. The test inspects it via `inspect.signature`.

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1+2+3 | 07c9a7f | feat(01-02): auth fix + core test suite |

## Requirements Addressed

- **TEST-04**: Auth middleware tests -- 10 tests covering healthz bypass, 401 variants, case-insensitive Bearer, Basic rejection
- **TEST-05**: SearXNGClient.search() tests -- happy path, param cleaning, error propagation
- **TEST-06**: SearXNGClient.config() tests -- happy path, error propagation
- **TEST-07**: Tool guardrail tests -- forbidden params excluded, expected params present

## Self-Check: PASSED

All 5 claimed files exist on disk. Commit 07c9a7f verified in git log.
