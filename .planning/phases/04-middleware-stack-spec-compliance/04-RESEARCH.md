# Phase 4: Middleware Stack + Spec Compliance - Research

**Researched:** 2026-04-10
**Domain:** ASGI middleware, MCP spec compliance, rate limiting, request logging
**Confidence:** HIGH

## Summary

Phase 4 rewrites the entire HTTP middleware stack as pure ASGI (eliminating `BaseHTTPMiddleware`), adds MCP spec-mandated Origin header validation, per-IP rate limiting, a deep `/readyz` health check, and structured request logging. The research confirmed that Starlette 1.0.0's `add_middleware` works identically with pure ASGI classes as with `BaseHTTPMiddleware` subclasses -- the `Middleware` class just calls `cls(app, *args, **kwargs)`, so any callable that accepts `(app, ...)` in `__init__` and implements `async __call__(self, scope, receive, send)` is compatible.

The critical finding is that **slowapi is a poor fit** for this project. Its ASGI middleware (`SlowAPIASGIMiddleware`) reaches into `scope["app"].state.limiter` and uses `_find_route_handler()` to check for `@limiter.exempt` decorators on Starlette route functions. Our MCP server has a single `/mcp` route that delegates to FastMCP's `StreamableHTTPASGIApp` -- there are no individual handler functions to decorate. A hand-rolled token-bucket rate limiter (simple dict + `time.monotonic()`) is the correct approach: ~30 lines of code, no new dependency, trivially testable, and path exemptions are explicit `if` checks rather than decorator magic.

The MCP spec (2025-03-26) explicitly states: "Servers **MUST** validate the `Origin` header on all incoming connections to prevent DNS rebinding attacks." The SDK (v1.27.0) includes `TransportSecuritySettings` with `allowed_origins` support, but our server doesn't use the SDK's built-in auth system. Our custom Origin middleware is the correct layer for this validation, following the same pattern as the SDK's own `TransportSecurityMiddleware._validate_origin()`: absent Origin = allowed (non-browser clients), present Origin must match allowlist.

**Primary recommendation:** Implement 4 pure-ASGI middleware classes (RequestLogMiddleware, OriginMiddleware, BearerAuthMiddleware, RateLimitMiddleware) plus a Starlette route for `/readyz`, using zero new dependencies beyond what is already installed.

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SEC-01 | BearerAuthMiddleware rewritten as pure ASGI (no BaseHTTPMiddleware) | Pure ASGI pattern verified against Starlette 1.0.0 source -- CORSMiddleware and TrustedHostMiddleware serve as reference implementations |
| SEC-02 | Bearer scheme parsing is case-insensitive | Already implemented and tested in current code; must be preserved in rewrite |
| SEC-03 | Origin header validation against MCP_ALLOWED_ORIGINS | MCP spec 2025-03-26 MUST requirement verified; SDK TransportSecurityMiddleware pattern documented |
| SEC-04 | MCP_HOST defaults to 127.0.0.1 | Config change in Settings; no middleware research needed |
| SEC-05 | Per-IP rate limiting, /healthz and /readyz exempt | Hand-rolled token bucket recommended (slowapi incompatible with FastMCP routing) |
| SEC-06 | Structured auth failure audit logging | structlog with classification fields (missing/malformed/wrong_token/origin_mismatch) |
| SEC-10 | X-Forwarded-For honored only when MCP_FORWARDED_ALLOW_IPS is set | uvicorn ProxyHeadersMiddleware modifies scope["client"]; our middleware reads it |
| OBS-02 | Request logging middleware with method/path/client_ip/status/duration_ms | Pure ASGI send-wrapper pattern captures response status from http.response.start message |
| REL-05 | /readyz deep health check via SearXNGClient.probe() | Starlette add_route on the app returned by streamable_http_app() |
| REL-06 | /readyz is authenticated (not bypassed) | Auth middleware does NOT exempt /readyz; only /healthz is exempt |
</phase_requirements>

## Project Constraints (from CLAUDE.md)

Key directives that constrain implementation:

- **Tech stack**: No new frameworks. Use Starlette, httpx, pydantic-settings, structlog already in deps
- **No BaseHTTPMiddleware**: "Known deprecation + bug classes; pure-ASGI only going forward" (Out of Scope table)
- **Middleware attached in build_app()**: Not at module import. `mcp.streamable_http_app()` called first, then middleware added
- **add_middleware order**: "middleware added later wraps middleware added earlier"
- **Auth failures return JSONResponse with 401 + WWW-Authenticate: Bearer**: Never raise
- **No env vars outside config.py**: All new settings go in Settings class
- **Secrets use SecretStr**: MCP_API_KEY comparison must use `.get_secret_value()` only at point of use
- **Timing-safe comparison via secrets.compare_digest**: Never use `==` for credentials
- **from __future__ import annotations**: At top of every .py file
- **Don't log secrets or full auth headers**: Never log token material (not even a prefix per SEC-06)
- **Single named logger per module**: `structlog.get_logger("mcp_searxng")`
- **Testing**: pytest + pytest-asyncio + respx; httpx ASGI transport for in-process tests

## Standard Stack

### Core (already installed -- no new dependencies)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| starlette | 1.0.0 | ASGI framework, middleware host, routing | [VERIFIED: uv.lock] Already pinned by mcp[cli] |
| mcp[cli] | 1.27.0 | FastMCP, StreamableHTTPASGIApp | [VERIFIED: uv.lock] streamable_http_app() returns Starlette instance |
| structlog | >=25.4 | Structured logging for all middleware | [VERIFIED: pyproject.toml] Already configured |
| uvicorn | 0.44.0 | ProxyHeadersMiddleware for X-Forwarded-For | [VERIFIED: uv.lock] Built-in middleware |

### No new dependencies needed

| Problem | Could Use | Why Not |
|---------|-----------|---------|
| Rate limiting | slowapi | Tightly coupled to Starlette route handler decorators; `_find_route_handler(app.routes, scope)` fails with FastMCP's single-route architecture; adds unnecessary dependency |
| Rate limiting | asgi-ratelimit | Overkill for single-server in-memory use case; adds dependency for ~30 lines of code |
| Token bucket | aiolimiter | Client-side rate limiter, not ASGI middleware; wrong abstraction |

**Installation:** No changes to pyproject.toml dependencies.

## Architecture Patterns

### Middleware Stack Order (CRITICAL)

Middleware wraps from outermost to innermost. The order in `build_app()` determines execution flow. Starlette's `add_middleware` inserts at position 0 of `user_middleware` (prepends), so the LAST `add_middleware` call runs FIRST.

```
Request flow (outermost to innermost):

  Client Request
      |
  [ServerErrorMiddleware]     <-- Starlette auto-adds (outermost)
      |
  [RequestLogMiddleware]      <-- add_middleware LAST (runs first after ServerError)
      |
  [OriginMiddleware]          <-- add_middleware third
      |
  [RateLimitMiddleware]       <-- add_middleware second
      |
  [BearerAuthMiddleware]      <-- add_middleware FIRST (runs last before app)
      |
  [ExceptionMiddleware]       <-- Starlette auto-adds (innermost)
      |
  [Router -> /mcp, /healthz, /readyz]
```

**Why this order:**

1. **RequestLogMiddleware outermost**: Sees every request including those rejected by Origin/Rate/Auth. Captures the real response status code. Starts the duration timer.
2. **OriginMiddleware before auth**: DNS rebinding defense should run before wasting time on token comparison. Rejects 403 immediately.
3. **RateLimitMiddleware before auth**: Rate limiting should apply to unauthenticated floods. Counting happens per IP before auth check. This prevents a brute-force token-guessing attack from bypassing the rate limiter.
4. **BearerAuthMiddleware innermost (of our stack)**: Validates token last. /healthz bypass happens here.

**build_app() call order** (because Starlette prepends):

```python
def build_app() -> ASGIApp:
    app = mcp.streamable_http_app()
    # ... lifespan composition, route additions ...

    # add_middleware prepends, so call order is REVERSED from execution order:
    app.add_middleware(BearerAuthMiddleware, api_key=..., ...)
    app.add_middleware(RateLimitMiddleware, rate_limit_per_minute=..., ...)
    app.add_middleware(OriginMiddleware, allowed_origins=..., ...)
    app.add_middleware(RequestLogMiddleware)
    return app
```

[VERIFIED: Starlette 1.0.0 `applications.py` line 101 -- `self.user_middleware.insert(0, Middleware(middleware_class, *args, **kwargs))` confirms prepend behavior]

### Pure ASGI Middleware Pattern

Reference implementation from Starlette 1.0.0's own CORSMiddleware and TrustedHostMiddleware:

```python
from __future__ import annotations

import json
import time
from starlette.types import ASGIApp, Receive, Scope, Send

class ExampleMiddleware:
    """Pure ASGI middleware -- no BaseHTTPMiddleware."""

    def __init__(self, app: ASGIApp, some_config: str = "default") -> None:
        self.app = app
        self.some_config = some_config

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # CRITICAL: Pass through non-HTTP scopes (lifespan, websocket)
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # ... middleware logic for HTTP requests ...
        await self.app(scope, receive, send)
```

**Key rules:**
1. `scope["type"] != "http"` MUST pass through to `self.app` unchanged -- lifespan events drive FastMCP's session manager
2. To short-circuit with an error response, use `JSONResponse(...)` or raw ASGI send calls
3. To capture response status, wrap `send` with a closure that intercepts `http.response.start`
4. `scope["client"]` is `(host, port)` tuple or `None` -- always handle the `None` case

[VERIFIED: Starlette 1.0.0 `middleware/cors.py` line 78-81 and `middleware/trustedhost.py` line 31-36 both use this exact pattern]

### Pattern 1: BearerAuthMiddleware (Pure ASGI Rewrite)

```python
# Source: Verified against Starlette 1.0.0 CORSMiddleware pattern
class BearerAuthMiddleware:
    """Pure ASGI bearer-token auth. Replaces BaseHTTPMiddleware version."""

    # Paths that bypass authentication entirely
    _UNAUTHENTICATED_PATHS: frozenset[str] = frozenset({"/healthz"})

    def __init__(self, app: ASGIApp, api_key: str) -> None:
        self.app = app
        self._expected_token = api_key

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path in self._UNAUTHENTICATED_PATHS:
            # /healthz: return JSON response directly, short-circuit
            body = json.dumps({"status": "ok"}).encode()
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    [b"content-type", b"application/json"],
                    [b"content-length", str(len(body)).encode()],
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return

        # Extract and validate bearer token
        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization", b"").decode("latin-1")
        parts = auth.split(" ", 1)

        if (
            len(parts) != 2
            or parts[0].lower() != "bearer"
            or not secrets.compare_digest(parts[1], self._expected_token)
        ):
            # Determine failure classification for audit log
            # classification = "missing" | "malformed" | "wrong_token"
            body = json.dumps({"error": "unauthorized"}).encode()
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    [b"content-type", b"application/json"],
                    [b"www-authenticate", b"Bearer"],
                    [b"content-length", str(len(body)).encode()],
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)
```

[VERIFIED: Pattern matches Starlette 1.0.0's TrustedHostMiddleware structure exactly]

### Pattern 2: RequestLogMiddleware (Capturing Response Status)

The challenge: this middleware sits outermost but needs the response status code, which is emitted by inner middleware/app via the `send` callable. Solution: wrap `send` with a closure.

```python
# Source: Derived from Starlette CORSMiddleware.send() wrapper pattern
class RequestLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.monotonic()
        status_code = 0

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.monotonic() - start) * 1000, 1)
            client = scope.get("client")
            client_ip = client[0] if client else "unknown"
            logger.info(
                "request",
                method=scope.get("method", ""),
                path=scope.get("path", ""),
                client_ip=client_ip,
                status=status_code,
                duration_ms=duration_ms,
            )
```

[VERIFIED: `functools.partial(self.send, ...)` wrapper pattern from Starlette CORSMiddleware `simple_response` method at line 152-154]

### Pattern 3: Hand-Rolled Token Bucket Rate Limiter

```python
import time
from collections import defaultdict

class TokenBucket:
    """Per-key token bucket for rate limiting. NOT thread-safe -- asyncio is single-threaded."""

    def __init__(self, rate: float, capacity: int) -> None:
        self._rate = rate           # tokens per second
        self._capacity = capacity   # max burst
        self._tokens: dict[str, float] = defaultdict(lambda: float(capacity))
        self._last: dict[str, float] = {}

    def consume(self, key: str) -> bool:
        now = time.monotonic()
        last = self._last.get(key, now)
        elapsed = now - last
        self._last[key] = now

        tokens = min(self._capacity, self._tokens[key] + elapsed * self._rate)
        if tokens >= 1.0:
            self._tokens[key] = tokens - 1.0
            return True
        self._tokens[key] = tokens
        return False

class RateLimitMiddleware:
    _EXEMPT_PATHS: frozenset[str] = frozenset({"/healthz", "/readyz"})

    def __init__(self, app: ASGIApp, rate_limit_per_minute: int = 60) -> None:
        self.app = app
        self._bucket = TokenBucket(
            rate=rate_limit_per_minute / 60.0,
            capacity=rate_limit_per_minute,
        )

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path in self._EXEMPT_PATHS:
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_ip = client[0] if client else "unknown"

        if not self._bucket.consume(client_ip):
            body = json.dumps({"error": "rate_limit_exceeded"}).encode()
            await send({
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    [b"content-type", b"application/json"],
                    [b"retry-after", b"60"],
                    [b"content-length", str(len(body)).encode()],
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)
```

**Why hand-rolled over slowapi:**
1. slowapi's `_ASGIMiddlewareResponder` calls `_find_route_handler(app.routes, scope)` -- our app has one catch-all FastMCP route, not individual handlers
2. slowapi expects `@limiter.exempt` decorators on handler functions -- we have no handler functions
3. slowapi stores state in `app.state.limiter` -- tight coupling we don't want
4. ~30 lines of code vs a new dependency with integration friction
5. Token bucket is trivially testable (inject a bucket, assert consume returns True/False)

[ASSUMED: asyncio single-threaded safety eliminates need for locks in token bucket]

### Pattern 4: OriginMiddleware

```python
class OriginMiddleware:
    """Validate Origin header per MCP spec 2025-03-26.

    - No Origin header: allowed (non-browser MCP clients)
    - Origin present + in allowlist: allowed
    - Origin present + NOT in allowlist: 403
    - MCP_ALLOWED_ORIGINS="*": all origins allowed
    """

    def __init__(self, app: ASGIApp, allowed_origins: list[str]) -> None:
        self.app = app
        self._allow_all = "*" in allowed_origins
        self._allowed = frozenset(allowed_origins) - {"*"}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        origin = headers.get(b"origin")

        if origin is None:
            # Non-browser client -- allowed per spec
            await self.app(scope, receive, send)
            return

        origin_str = origin.decode("latin-1")

        if self._allow_all or origin_str in self._allowed:
            await self.app(scope, receive, send)
            return

        # Origin mismatch -> 403
        body = json.dumps({"error": "origin_not_allowed"}).encode()
        await send({
            "type": "http.response.start",
            "status": 403,
            "headers": [
                [b"content-type", b"application/json"],
                [b"content-length", str(len(body)).encode()],
            ],
        })
        await send({"type": "http.response.body", "body": body})
```

[CITED: https://modelcontextprotocol.io/specification/2025-03-26/basic/transports -- "Servers MUST validate the Origin header on all incoming connections to prevent DNS rebinding attacks"]

[VERIFIED: SDK's TransportSecurityMiddleware._validate_origin() at mcp/server/transport_security.py lines 67-87 follows identical pattern: absent Origin = True, present Origin must match allowlist]

### Pattern 5: /readyz Route

The `/readyz` endpoint must be added as a Starlette route on the app returned by `streamable_http_app()`. It goes through authentication middleware (not exempt like `/healthz`).

```python
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

async def readyz(request: Request) -> JSONResponse:
    """Deep health check -- probes upstream SearXNG."""
    try:
        ok = await get_client().probe()
        if ok:
            return JSONResponse({"status": "ok"}, status_code=200)
        return JSONResponse({"status": "upstream_unreachable"}, status_code=503)
    except Exception:
        return JSONResponse({"status": "upstream_unreachable"}, status_code=503)
```

Added to the app via `app.routes.append(Route("/readyz", readyz, methods=["GET"]))` before middleware stack is built (i.e., before first request).

The `probe()` method on `SearXNGClient` should be a lightweight GET to `/config` (or `/healthz` if SearXNG has one) with a short, independent timeout (e.g., 5s) that does NOT use the full retry machinery or the `searxng_total_budget`. This prevents a slow probe from blocking the readyz response.

[VERIFIED: Starlette 1.0.0 `routing.py` line 723-738 -- `Router.add_route()` appends a `Route` to `self.routes`]

### Anti-Patterns to Avoid

- **Using BaseHTTPMiddleware**: Starlette keeps it for backward compat but it has known issues with streaming responses and exception handling. Our codebase explicitly bans it.
- **Checking scope["path"] instead of headers dict for auth**: Headers are in `scope["headers"]` as a list of `[name_bytes, value_bytes]` tuples, NOT `scope["path"]`. The path is separate.
- **Forgetting lifespan pass-through**: If `scope["type"] != "http"` is not handled first, lifespan events won't reach FastMCP's session manager and the server will hang on startup.
- **Using `==` for token comparison**: Must use `secrets.compare_digest` to prevent timing attacks.
- **Logging any token material in auth failure**: SEC-06 explicitly forbids this -- log classification only.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| X-Forwarded-For parsing | Custom header parser | uvicorn's `ProxyHeadersMiddleware` (via `proxy_headers=True` + `forwarded_allow_ips`) | Handles trusted proxy chains, IPv4/IPv6, CIDR ranges [VERIFIED: uvicorn `middleware/proxy_headers.py`] |
| Structured logging | Custom JSON formatter | structlog (already installed) | Pipeline processor architecture, stdlib integration |
| JSON response serialization | Manual `json.dumps` + ASGI sends | Use direct ASGI sends for middleware short-circuits (simpler, no Starlette Request/Response overhead) | Middleware operates at ASGI level, not Starlette level |

**Key insight:** The rate limiter IS hand-rolled because slowapi's architecture fundamentally conflicts with FastMCP's single-route design. But X-Forwarded-For parsing is NOT hand-rolled because uvicorn already does it correctly with proper trusted-proxy validation.

## Common Pitfalls

### Pitfall 1: Lifespan Events Blocked by Middleware

**What goes wrong:** Middleware that doesn't pass through `scope["type"] == "lifespan"` blocks FastMCP's session manager from starting, causing the server to hang indefinitely on startup.
**Why it happens:** Developers add `if scope["type"] != "http": return` (silently dropping non-HTTP) instead of `if scope["type"] != "http": await self.app(scope, receive, send); return`.
**How to avoid:** Every middleware MUST have the lifespan pass-through as its first check. Write a test that sends a lifespan.startup scope through the middleware and asserts it reaches the inner app.
**Warning signs:** Server starts but no log output, no port binding, hangs after "Starting server..."

### Pitfall 2: Headers List vs Dict

**What goes wrong:** Treating `scope["headers"]` as a dict when it's a list of `[bytes, bytes]` tuples. Duplicate headers (like multiple Cookie headers) are valid in HTTP.
**Why it happens:** Starlette's `Headers(scope=scope)` wraps this nicely, but in pure ASGI you work with raw tuples.
**How to avoid:** Either use `dict(scope["headers"])` (loses duplicates -- OK for Origin/Authorization which are single-valued) or iterate the list for multi-valued headers.
**Warning signs:** KeyError on header access, missing headers.

### Pitfall 3: add_middleware Order Confusion

**What goes wrong:** Middleware runs in unexpected order because `add_middleware` prepends (inserts at position 0).
**Why it happens:** Intuition says "first added = first to run" but Starlette does the opposite: last added = first to run (outermost).
**How to avoid:** Comment the intended execution order in `build_app()`. Add the middleware in REVERSE order of desired execution.
**Warning signs:** Rate limiter runs after auth (allows unlimited unauthenticated floods), request logger misses 403 responses.

[VERIFIED: Starlette `applications.py` line 101: `self.user_middleware.insert(0, ...)`]

### Pitfall 4: Missing Content-Length on Error Responses

**What goes wrong:** Sending JSON error bodies without `content-length` header causes httpx test client to hang or fail.
**Why it happens:** When using raw ASGI sends (not Starlette Response objects), you must manually set content-length.
**How to avoid:** Always include `[b"content-length", str(len(body)).encode()]` in the headers list.
**Warning signs:** Tests hang, client receives incomplete response.

### Pitfall 5: Token Bucket Memory Leak

**What goes wrong:** The token bucket dict grows unboundedly as unique IPs accumulate.
**Why it happens:** No eviction policy for stale entries.
**How to avoid:** Periodically prune entries not accessed in the last N minutes. A simple approach: check dict size on each `consume()` call, and if above threshold, remove entries older than 2x the window.
**Warning signs:** Slowly growing memory in long-running containers.

### Pitfall 6: scope["client"] is None in Tests

**What goes wrong:** `scope["client"]` can be `None` when using httpx `ASGITransport` in tests (depending on version/config).
**Why it happens:** httpx ASGITransport may not set `client` in the scope.
**How to avoid:** Always guard with `client = scope.get("client"); ip = client[0] if client else "unknown"`.
**Warning signs:** `TypeError: 'NoneType' object is not subscriptable` in tests.

## Code Examples

### Sending a JSON Error Response from Pure ASGI Middleware

```python
# Source: Starlette Response.__call__ (responses.py line 163-167)
async def _send_json_error(send, status: int, body: dict, extra_headers: list | None = None):
    """Helper to send a JSON error response in pure ASGI."""
    payload = json.dumps(body).encode()
    headers = [
        [b"content-type", b"application/json"],
        [b"content-length", str(len(payload)).encode()],
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": headers,
    })
    await send({"type": "http.response.body", "body": payload})
```

### Reading Headers from ASGI Scope

```python
# Source: Starlette Headers(scope=scope) implementation
# For single-valued headers (Origin, Authorization), dict() is sufficient
headers = dict(scope.get("headers", []))  # {b"header-name": b"value"}
origin = headers.get(b"origin")  # bytes or None
auth = headers.get(b"authorization", b"").decode("latin-1")
```

### Getting Client IP (with Proxy Support)

```python
# Source: uvicorn ProxyHeadersMiddleware (middleware/proxy_headers.py)
# When proxy_headers=True and forwarded_allow_ips is set in uvicorn.run(),
# scope["client"] is already updated to the real client IP.
client = scope.get("client")
client_ip = client[0] if client else "unknown"
```

### Adding /readyz Route to the Starlette App

```python
# Source: Starlette applications.py add_route -> routing.py Router.add_route
from starlette.routing import Route

def build_app() -> ASGIApp:
    app = mcp.streamable_http_app()
    # Add /readyz BEFORE middleware (routes are on the inner router)
    app.routes.append(Route("/readyz", readyz_handler, methods=["GET"]))
    # ... add middleware ...
    return app
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| BaseHTTPMiddleware | Pure ASGI classes | Starlette 0.36+ deprecation warnings | No streaming bugs, better perf, no anyio task group overhead |
| SSE transport (MCP 2024-11-05) | Streamable HTTP (MCP 2025-03-26) | March 2025 | Origin validation now a MUST requirement |
| No Origin validation | MUST validate Origin | MCP spec 2025-03-26 | DNS rebinding protection mandatory |
| slowapi with BaseHTTPMiddleware | slowapi with SlowAPIASGIMiddleware OR hand-rolled | slowapi docs updated | ASGI variant available but still route-coupled |

**Deprecated/outdated:**
- `starlette.middleware.base.BaseHTTPMiddleware`: Still works but creates task group overhead, streaming issues, exception handling quirks. Project explicitly bans it.
- MCP SSE transport: Superseded by Streamable HTTP in 2025-03-26 spec.

## New Settings Fields (config.py)

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `mcp_host` | `str` | **CHANGE to `"127.0.0.1"`** | SEC-04: Default to localhost, Docker override to 0.0.0.0 |
| `mcp_allowed_origins` | `list[str]` | `["*"]` | SEC-03: Comma-separated origins or "*" for allow-all |
| `rate_limit_per_minute` | `int` | `60` | SEC-05: Requests per minute per IP |
| `mcp_forwarded_allow_ips` | `str` | `""` | SEC-10: Trusted proxy IPs for X-Forwarded-For (empty = disabled) |

## Assumptions Log

> List all claims tagged [ASSUMED] in this research. The planner and discuss-phase use this
> section to identify decisions that need user confirmation before execution.

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | asyncio single-threaded safety eliminates need for locks in token bucket | Pattern 3 | Race condition in rate limiter if uvicorn runs with workers>1 -- but single-process is the deployment model |
| A2 | scope["client"] may be None in httpx ASGITransport tests | Pitfall 6 | Tests could crash; easy to verify empirically |

## Open Questions

1. **Token bucket memory eviction strategy**
   - What we know: Simple dict grows with unique IPs. In a Docker single-container deployment behind a reverse proxy, the effective client population is small.
   - What's unclear: Whether to implement eviction now or defer to v2 (Redis-backed distributed limiter is in v2 scope).
   - Recommendation: Implement a simple size-check eviction in `consume()` that prunes entries older than 2x the window. Keeps it bounded without complexity.

2. **SearXNGClient.probe() implementation**
   - What we know: Needs a lightweight upstream check with its own short timeout. `/config` endpoint is read-only and always available when SearXNG is running.
   - What's unclear: Should `probe()` use the retry machinery or be a single shot? Should it have its own timeout field in Settings?
   - Recommendation: Single-shot GET to `/config` with a hardcoded 5s timeout (no retries, no stamina). The probe's purpose is "is upstream reachable RIGHT NOW", not "can we eventually reach upstream". Add a `readyz_timeout` field to Settings if configurability is desired.

3. **MCP_ALLOWED_ORIGINS default value**
   - What we know: Default `"*"` means all origins allowed, which is permissive. The MCP spec says servers MUST validate, but `"*"` technically validates (and allows everything).
   - What's unclear: Whether the default should be more restrictive.
   - Recommendation: Default to `"*"` for backward compatibility and ease of initial setup. Document the security implication in `.env.example`. Operators behind a reverse proxy can restrict.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.x + pytest-asyncio 1.3.x |
| Config file | `pyproject.toml` [tool.pytest.ini_options] |
| Quick run command | `uv run pytest tests/ -x` |
| Full suite command | `uv run pytest tests/` |

### Phase Requirements -> Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| SEC-01 | BearerAuthMiddleware is pure ASGI (no BaseHTTPMiddleware import) | unit | `uv run pytest tests/test_auth_middleware.py -x` | Rewrite existing |
| SEC-02 | Bearer scheme case-insensitive | unit | `uv run pytest tests/test_auth_middleware.py::test_bearer_lowercase_accepted -x` | Existing (adapt) |
| SEC-03 | Origin validation (missing=allow, mismatch=403, match=allow, *=allow-all) | unit | `uv run pytest tests/test_origin_middleware.py -x` | Wave 0 |
| SEC-04 | MCP_HOST defaults to 127.0.0.1 | unit | `uv run pytest tests/test_config.py -x` | Wave 0 |
| SEC-05 | Rate limiting (exceed=429, exempt paths pass) | unit | `uv run pytest tests/test_rate_limit.py -x` | Wave 0 |
| SEC-06 | Auth failure audit log (classification, no token material) | unit | `uv run pytest tests/test_auth_middleware.py::test_auth_failure_audit_log -x` | Wave 0 |
| SEC-10 | X-Forwarded-For honored only with MCP_FORWARDED_ALLOW_IPS | integration | `uv run pytest tests/test_proxy_headers.py -x` | Wave 0 |
| OBS-02 | Request log (method, path, client_ip, status, duration_ms) | unit | `uv run pytest tests/test_request_log.py -x` | Wave 0 |
| REL-05 | /readyz returns 200 when upstream OK, 503 when not | unit | `uv run pytest tests/test_readyz.py -x` | Wave 0 |
| REL-06 | /readyz requires authentication | unit | `uv run pytest tests/test_readyz.py::test_readyz_requires_auth -x` | Wave 0 |

### Sampling Rate
- **Per task commit:** `uv run pytest tests/ -x`
- **Per wave merge:** `uv run pytest tests/`
- **Phase gate:** Full suite green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_origin_middleware.py` -- covers SEC-03
- [ ] `tests/test_rate_limit.py` -- covers SEC-05
- [ ] `tests/test_request_log.py` -- covers OBS-02
- [ ] `tests/test_readyz.py` -- covers REL-05, REL-06
- [ ] `tests/test_proxy_headers.py` -- covers SEC-10
- [ ] `tests/test_config.py` -- covers SEC-04 (may fold into existing tests)
- [ ] Update `tests/test_auth_middleware.py` -- adapt for pure ASGI, add SEC-06 audit log tests

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | Bearer token via BearerAuthMiddleware (pure ASGI), timing-safe comparison |
| V3 Session Management | no | MCP SDK handles session IDs internally |
| V4 Access Control | yes | Origin validation (OriginMiddleware), rate limiting (RateLimitMiddleware) |
| V5 Input Validation | yes | Origin header parsing, bearer token format validation |
| V6 Cryptography | no | No cryptographic operations beyond secrets.compare_digest |

### Known Threat Patterns for ASGI + MCP

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| DNS rebinding | Elevation of Privilege | Origin header validation (OriginMiddleware) -- MCP spec MUST |
| Brute-force token guessing | Spoofing | Rate limiting per IP + timing-safe comparison |
| X-Forwarded-For spoofing | Spoofing | uvicorn ProxyHeadersMiddleware with trusted proxy allowlist |
| Unauthenticated DoS via /readyz | Denial of Service | /readyz is authenticated (REL-06), /healthz is shallow and cheap |
| Token timing side-channel | Information Disclosure | secrets.compare_digest for constant-time comparison |
| Log injection via headers | Tampering | structlog automatically escapes; never log raw header values |

## Sources

### Primary (HIGH confidence)
- Starlette 1.0.0 source code (installed in .venv) -- `middleware/base.py`, `middleware/cors.py`, `middleware/trustedhost.py`, `applications.py`, `routing.py`, `responses.py`, `types.py`
- MCP SDK 1.27.0 source code (installed in .venv) -- `server/fastmcp/server.py`, `server/transport_security.py`
- uvicorn 0.44.0 source code (installed in .venv) -- `middleware/proxy_headers.py`
- MCP Specification 2025-03-26 Transports -- https://modelcontextprotocol.io/specification/2025-03-26/basic/transports

### Secondary (MEDIUM confidence)
- slowapi GitHub repository and docs -- https://github.com/laurentS/slowapi, examples.md, middleware.py source
- slowapi utility functions (get_remote_address, get_ipaddr) -- verified via GitHub source

### Tertiary (LOW confidence)
- WebSearch results on ASGI rate limiting patterns (multiple sources corroborate hand-rolled approach for simple cases)

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - All versions verified from uv.lock, no new dependencies
- Architecture: HIGH - All patterns verified against installed Starlette 1.0.0 source code
- Middleware ordering: HIGH - Verified `add_middleware` prepend behavior in Starlette source
- Rate limiting decision: HIGH - slowapi incompatibility verified by reading its source code
- MCP Origin spec: HIGH - Verified from official spec URL and SDK source
- Pitfalls: HIGH - Derived from source code analysis, not hearsay

**Research date:** 2026-04-10
**Valid until:** 2026-05-10 (stable -- Starlette 1.0.0 and MCP 1.27.0 are pinned)
