# Phase 4: Middleware Stack + Spec Compliance - Context

**Gathered:** 2026-04-10
**Status:** Ready for planning
**Mode:** auto

<domain>
## Phase Boundary

Rewrite auth as pure ASGI, add Origin validation, request logging middleware, rate limiting, /readyz deep health check, and structured auth-failure audit logging.

**Requirements:** SEC-01, SEC-02, SEC-03, SEC-04, SEC-05, SEC-06, SEC-10, OBS-02, REL-05, REL-06

**Success Criteria (from ROADMAP.md):**
1. BearerAuthMiddleware is pure ASGI (no BaseHTTPMiddleware import), case-insensitive Bearer, returns 403 on Origin mismatch
2. Every HTTP request produces structured log with method/path/client_ip/status/duration_ms from RequestLogMiddleware
3. Per-IP rate limiting: 429 after exceeding RATE_LIMIT_PER_MINUTE; /healthz and /readyz exempt
4. GET /readyz with valid token → 200 (upstream reachable) or 503 (unreachable); without token → 401
5. Auth failures emit structured warning with client_ip and classification, never token material

</domain>

<decisions>
## Implementation Decisions

### Pure ASGI Middleware (SEC-01)
- **D-01:** Rewrite BearerAuthMiddleware as a pure ASGI class with `async def __call__(self, scope, receive, send)`. Must pass through lifespan events (`scope["type"] == "lifespan"`) to the inner app untouched.
- **D-02:** Remove all imports of `starlette.middleware.base.BaseHTTPMiddleware` from the codebase.
- **D-03:** For HTTP responses (401, 403), build raw ASGI response by sending `http.response.start` + `http.response.body` events directly, rather than using Starlette's JSONResponse (which requires BaseHTTPMiddleware's request/response abstraction).

### Bearer Auth (SEC-02, already done in Phase 1)
- **D-04:** SEC-02 (case-insensitive Bearer) is already implemented. The pure ASGI rewrite preserves this behavior.

### Origin Validation (SEC-03)
- **D-05:** Add `MCP_ALLOWED_ORIGINS` env var to Settings (comma-separated list or `*`). Default: `*` (allow all origins, since most MCP clients are non-browser).
- **D-06:** In the auth middleware, after the healthz bypass check: if the request has an `Origin` header AND `MCP_ALLOWED_ORIGINS` is not `*`, validate the Origin against the allowed list. Mismatch → 403. No `Origin` header → allowed (non-browser clients).

### MCP_HOST Default (SEC-04)
- **D-07:** Change `MCP_HOST` default from `0.0.0.0` to `127.0.0.1` in Settings. Docker Compose overrides to `0.0.0.0` via `.env`. This is a security posture improvement — bind to localhost by default.

### Rate Limiting (SEC-05)
- **D-08:** Use a hand-rolled in-memory token bucket for rate limiting (per research recommendation — slowapi has integration concerns with pure ASGI). Simple dict keyed by client IP, sliding window counter.
- **D-09:** New `RATE_LIMIT_PER_MINUTE` env var (default 60). `/healthz` and `/readyz` bypass the limiter.
- **D-10:** Rate limiting middleware is a separate pure ASGI class, applied as the outermost middleware (before auth).

### Auth Failure Audit Logging (SEC-06)
- **D-11:** On auth failure, emit `logger.warning("auth_failure", client_ip=..., reason=...)` with classification: `missing` (no header), `malformed` (can't parse), `wrong_token` (valid format, wrong value), `origin_mismatch` (Origin rejected). Never log token material.

### Proxy Headers (SEC-10)
- **D-12:** Add `MCP_FORWARDED_ALLOW_IPS` env var (default empty). When set, the rate limiter and request logger extract client IP from `X-Forwarded-For` header. When empty, use `scope["client"][0]` directly.
- **D-13:** Pass `proxy_headers` and `forwarded_allow_ips` to `uvicorn.run()` in `__main__.py`.

### Request Logging (OBS-02)
- **D-14:** `RequestLogMiddleware` is a pure ASGI class wrapping the entire middleware stack. Captures method, path, client_ip, status, duration_ms for every request including rejections.
- **D-15:** The middleware intercepts `http.response.start` to capture the status code, then logs after response completes.

### /readyz Endpoint (REL-05, REL-06)
- **D-16:** Add a `probe()` method to SearXNGClient with its own short timeout (5s, not sharing total_budget).
- **D-17:** Handle /readyz inside the auth middleware (after auth check passes). Calls `get_client().probe()` — returns 200 or 503.
- **D-18:** /readyz is authenticated (no bypass). /healthz remains unauthenticated.

### Middleware Ordering (critical)
- **D-19:** From outermost to innermost:
  1. RequestLogMiddleware (sees everything, logs final status)
  2. RateLimitMiddleware (429 before auth to save work)
  3. BearerAuthMiddleware (401/403 + Origin + /healthz bypass + /readyz handler)
  4. FastMCP Streamable HTTP app (inner)

### Config Fields
- **D-20:** New Settings fields: `mcp_allowed_origins`, `rate_limit_per_minute`, `mcp_forwarded_allow_ips`

### Claude's Discretion
- Whether to put middleware classes in server.py or a new middleware.py file
- Exact token bucket implementation details
- Whether /readyz response includes upstream URL or just status
- Test organization

</decisions>

<canonical_refs>
## Canonical References

- `.planning/research/SUMMARY.md` — middleware ordering proofs, pure ASGI pattern
- `.planning/research/ARCHITECTURE.md` §3.1, §3.3 — middleware stack design
- `.planning/research/PITFALLS.md` — BaseHTTPMiddleware deprecation issues
- `src/mcp_searxng/server.py` — current BearerAuthMiddleware, build_app()
- `src/mcp_searxng/searxng_client.py` — needs probe() method
- `src/mcp_searxng/config.py` — needs new fields

</canonical_refs>

<deferred>
## Deferred Ideas

- Redis-backed distributed rate limiting (v2 scope, SEC2-03)
- OAuth/OIDC auth (v2 scope, SEC2-01)
- Per-request request_id in structlog contextvars (nice-to-have, not required)

</deferred>

---

*Phase: 04-middleware-stack-spec-compliance*
*Context gathered: 2026-04-10*
