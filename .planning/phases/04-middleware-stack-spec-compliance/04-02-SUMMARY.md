---
phase: 04-middleware-stack-spec-compliance
plan: 02
subsystem: tests
tags: [testing, middleware, auth-audit, origin, rate-limit, request-log, readyz, probe, config]
dependency_graph:
  requires: [pure-asgi-middleware, origin-validation, rate-limiting, request-logging, readyz-probe, auth-audit-logging]
  provides: [middleware-test-coverage, probe-tests, config-defaults-tests]
  affects: [tests/conftest.py, tests/test_auth_middleware.py, tests/test_searxng_client.py, tests/test_config.py, tests/test_origin_middleware.py, tests/test_rate_limit.py, tests/test_readyz.py, tests/test_request_log.py]
tech_stack:
  added: []
  patterns: [make_app-factory-fixture, structlog-capture_logs, respx-mock-probe, asgi-transport-raise-app-exceptions-false]
key_files:
  created:
    - tests/test_config.py
    - tests/test_origin_middleware.py
    - tests/test_rate_limit.py
    - tests/test_readyz.py
    - tests/test_request_log.py
  modified:
    - tests/conftest.py
    - tests/test_auth_middleware.py
    - tests/test_searxng_client.py
decisions:
  - "make_app factory fixture replaces srv._settings/_client for custom config per test"
  - "structlog.testing.capture_logs() used for all log assertion tests (auth audit, request log)"
  - "respx.mock used for /readyz tests to mock upstream SearXNG /config endpoint"
  - "raise_app_exceptions=False on ASGITransport for tests that pass auth/origin but hit uninitialized MCP session"
  - "Config tests pass _env_file=None to avoid .env interference"
metrics:
  duration: "14m 18s"
  completed: "2026-04-10T22:09:28Z"
  tasks_completed: 2
  tasks_total: 2
  files_changed: 8
  tests_passed: 63
  tests_skipped: 1
---

# Phase 04 Plan 02: Middleware Stack Tests Summary

Comprehensive test coverage for all Phase 4 middleware: 29 new tests across 6 new/updated files covering auth audit logging, origin validation, rate limiting, request logging, /readyz deep health, probe(), and config defaults

## What Was Done

### Task 1: conftest updates + config/probe/auth audit/origin tests (d405a44)

- **conftest.py**: Added `make_app` factory fixture that builds ASGI apps with custom Settings overrides, resetting server module caches before and after
- **tests/test_config.py** (new, 4 tests): Verifies SEC-04 config defaults -- mcp_host=127.0.0.1, mcp_allowed_origins=["*"], rate_limit_per_minute=60, mcp_forwarded_allow_ips=""
- **tests/test_searxng_client.py**: Replaced 2 skipped probe() stubs with 3 real tests using @respx.mock -- probe returns True on 200, False on 500, False on ConnectError
- **tests/test_auth_middleware.py**: Added 3 SEC-06 audit log tests using structlog.testing.capture_logs() -- verifies "missing" classification, "wrong_token" classification, and that token material never appears in logs
- **tests/test_origin_middleware.py** (new, 6 tests): SEC-03 origin validation -- no origin=allow, matching=allow, mismatch=403, wildcard=allow-all, JSON error body, multiple origins

### Task 2: rate limit + request log + readyz tests (d405a44)

- **tests/test_rate_limit.py** (new, 4 tests): SEC-05 rate limiting -- within limit=200, exceed=429 with Retry-After header, /healthz exempt, /readyz exempt
- **tests/test_request_log.py** (new, 4 tests): OBS-02 request logging -- required fields present (method/path/client_ip/status/duration_ms), captures 401 status, captures 403 origin mismatch, captures 429 rate limit
- **tests/test_readyz.py** (new, 5 tests): REL-05/REL-06 deep health check -- upstream ok=200, upstream ConnectError=503, upstream 500=503, no auth=401, wrong token=401

## Test Count Summary

| File | Before | After | New |
|------|--------|-------|-----|
| tests/conftest.py | 0 fixtures (4 total) | 0 fixtures (5 total) | +1 make_app fixture |
| tests/test_config.py | (new) | 4 | +4 |
| tests/test_searxng_client.py | 14 (2 skipped) | 16 (0 skipped) | +3 (replaced 2 stubs) |
| tests/test_auth_middleware.py | 10 | 13 | +3 |
| tests/test_origin_middleware.py | (new) | 6 | +6 |
| tests/test_rate_limit.py | (new) | 4 | +4 |
| tests/test_request_log.py | (new) | 4 | +4 |
| tests/test_readyz.py | (new) | 5 | +5 |
| **Total new tests** | | | **29** |

Full suite: 63 passed, 1 skipped (stdio stub for Phase 5)

## Requirement Coverage

| Requirement | Test File | Tests |
|-------------|-----------|-------|
| SEC-01, SEC-02 | test_auth_middleware.py | 13 tests (10 existing + 3 audit) |
| SEC-03 | test_origin_middleware.py | 6 tests |
| SEC-04 | test_config.py | 4 tests |
| SEC-05 | test_rate_limit.py | 4 tests |
| SEC-06 | test_auth_middleware.py | 3 audit log tests |
| SEC-10 | test_config.py | forwarded_allow_ips default test |
| OBS-02 | test_request_log.py | 4 tests |
| REL-05 | test_readyz.py + test_searxng_client.py | 3 readyz + 3 probe tests |
| REL-06 | test_readyz.py | 2 auth-required tests |

## Deviations from Plan

None -- plan executed exactly as written.

## Verification Results

- `uv run ruff check tests/` -- all checks passed
- `uv run pytest tests/ -x -q` -- 63 passed, 1 skipped
- `uv run pytest tests/ --co -q` -- 64 tests collected
- Only 1 skipped test: `test_stdio_stdout_contains_only_jsonrpc` (Phase 5 scope)

## Self-Check: PASSED

All 8 test files verified present on disk. SUMMARY.md verified present. Commit d405a44 verified in git log.
