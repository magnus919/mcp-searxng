---
phase: 04-middleware-stack-spec-compliance
plan: 01
subsystem: middleware
tags: [asgi, middleware, security, rate-limiting, origin-validation, observability, health-check]
dependency_graph:
  requires: [bearer-auth, settings, searxng-client]
  provides: [pure-asgi-middleware, origin-validation, rate-limiting, request-logging, readyz-probe, auth-audit-logging]
  affects: [src/mcp_searxng/server.py, src/mcp_searxng/config.py, src/mcp_searxng/searxng_client.py, src/mcp_searxng/__main__.py, .env.example]
tech_stack:
  added: []
  patterns: [pure-asgi-middleware, token-bucket-rate-limiter, send-wrapper-status-capture, asgi-json-response-helper]
key_files:
  created: []
  modified:
    - src/mcp_searxng/config.py
    - src/mcp_searxng/searxng_client.py
    - src/mcp_searxng/server.py
    - src/mcp_searxng/__main__.py
    - .env.example
decisions:
  - "Pure ASGI middleware pattern: __call__(self, scope, receive, send) with no BaseHTTPMiddleware inheritance"
  - "TokenBucket rate limiter with 10K key prune threshold and 120s stale age"
  - "MCP_HOST default changed to 127.0.0.1 (Docker overrides via .env)"
  - "Middleware execution order: RequestLog -> Origin -> RateLimit -> BearerAuth -> app"
  - "/readyz requires authentication (REL-06), /healthz does not"
  - "Auth failure audit log classifies as missing/malformed/wrong_token/origin_mismatch without logging token material"
  - "probe() uses hardcoded 5s timeout, single-shot (no retries via stamina)"
metrics:
  duration: "7m 6s"
  completed: "2026-04-10T21:49:21Z"
  tasks_completed: 3
  tasks_total: 3
  files_changed: 5
  tests_passed: 34
  tests_skipped: 3
---

# Phase 04 Plan 01: Pure ASGI Middleware Stack Summary

Pure ASGI middleware rewrite replacing BaseHTTPMiddleware with four composable middleware classes (BearerAuth, Origin, RateLimit, RequestLog), plus /readyz deep health check via SearXNGClient.probe() and auth failure audit logging with classification

## What Was Done

### Task 1: Config fields + SearXNGClient.probe() (9b28056)

- Changed `mcp_host` default from `0.0.0.0` to `127.0.0.1` (SEC-04/D-07); Docker overrides via `.env`
- Added `mcp_allowed_origins: list[str]` (default `["*"]`) for MCP spec Origin validation
- Added `rate_limit_per_minute: int` (default `60`) for per-IP rate limiting
- Added `mcp_forwarded_allow_ips: str` (default `""`) for uvicorn proxy header processing
- Added `SearXNGClient.probe()` method: single-shot GET `/config` with 5s timeout, returns bool, no retries
- Updated `.env.example` with documentation for all new env vars

### Task 2: Rewrite middleware stack as pure ASGI (3867db9)

Complete rewrite of `src/mcp_searxng/server.py`:

- **Removed** `BaseHTTPMiddleware` import entirely (zero references in `src/`)
- **Added** `_send_json()` helper for pure ASGI JSON error responses
- **Added** `TokenBucket` class: per-key token bucket with automatic pruning at 10K keys / 120s stale age
- **Added** `RequestLogMiddleware`: pure ASGI, captures status via send wrapper, logs method/path/client_ip/status/duration_ms
- **Added** `OriginMiddleware`: pure ASGI, validates Origin header per MCP spec 2025-03-26 (absent=allow, match=allow, mismatch=403, `*`=allow-all)
- **Added** `RateLimitMiddleware`: pure ASGI, per-IP token bucket, exempts /healthz and /readyz, returns 429 with Retry-After header
- **Rewrote** `BearerAuthMiddleware` as pure ASGI with `__call__(self, scope, receive, send)`:
  - /healthz bypasses auth (orchestrator probes)
  - /readyz requires auth (REL-06)
  - Auth failure audit logging with classification: missing, malformed, wrong_token
  - Token comparison via `secrets.compare_digest` (timing-safe)
  - Never logs token material
- **Added** `_readyz()` route handler: calls `get_client().probe()`, returns 200 or 503
- **Rewrote** `build_app()`: adds /readyz route, composes middleware in reverse execution order (BearerAuth, RateLimit, Origin, RequestLog)

### Task 3: __main__.py proxy_headers + test verification (2bf26f7)

- Updated `main()` to use `dict[str, Any]` kwargs pattern for uvicorn.run()
- Conditionally passes `proxy_headers=True` and `forwarded_allow_ips` when `mcp_forwarded_allow_ips` is set (SEC-10)
- Added `from typing import Any` import
- All 34 existing tests pass with zero regressions, 3 skipped stubs remain

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed ruff line-length violation in config.py**
- **Found during:** Task 3 verification (ruff check)
- **Issue:** `mcp_host` description string exceeded 100-char line limit (E501)
- **Fix:** Wrapped description in parenthesized multi-line string; ran `ruff format` to normalize
- **Files modified:** `src/mcp_searxng/config.py`
- **Commit:** 2bf26f7

## Decisions Made

1. **Pure ASGI pattern**: All middleware uses `__call__(self, scope, receive, send)` with explicit `scope["type"] != "http"` passthrough for lifespan support
2. **Token bucket over sliding window**: Simpler, O(1) per request, naturally handles burst; prune logic prevents unbounded memory
3. **Middleware order via add_middleware reversal**: Starlette prepends each middleware, so BearerAuth added first (innermost) and RequestLog added last (outermost)
4. **probe() independent of retry machinery**: Uses hardcoded 5s timeout, answers "is upstream reachable RIGHT NOW" not "can we eventually reach it"
5. **/readyz behind auth**: Only valid token holders can trigger upstream probes (REL-06), preventing probe-based DoS

## Verification Results

- `grep -r "BaseHTTPMiddleware" src/ --include="*.py"` -- no matches (PASS)
- `uv run ruff check src/` -- all checks passed
- `uv run ruff format --check src/` -- 6 files already formatted
- `uv run pytest tests/ -x -v --timeout=30` -- 34 passed, 3 skipped
- All four middleware classes have pure ASGI `__call__(self, scope, receive, send)` signature (verified via inspect)
- TokenBucket consume/reject cycle verified

## Self-Check: PASSED

All 5 modified files verified present on disk. All 3 commit hashes (9b28056, 3867db9, 2bf26f7) verified in git log.
