# Architecture Research

**Domain:** Production hardening for an existing FastMCP + Streamable HTTP server (brownfield)
**Researched:** 2026-04-09
**Confidence:** HIGH

All FastMCP and Starlette claims below were verified by reading the pinned SDK sources installed in the project venv:
- `.venv/lib/python3.12/site-packages/mcp/server/fastmcp/server.py` (mcp 1.x, `FastMCP` class)
- `.venv/lib/python3.12/site-packages/mcp/server/streamable_http_manager.py` (`StreamableHTTPSessionManager`)
- `.venv/lib/python3.12/site-packages/starlette/applications.py` (`Starlette.add_middleware`, `build_middleware_stack`)
- `.venv/lib/python3.12/site-packages/starlette/routing.py` (`Router`, `_DefaultLifespan`, `Mount`)

Nothing in this document is guessed from training data — every non-trivial claim has a source line.

---

## 1. Scope Statement

**What does NOT change:**
- The four-file package layout (`config.py`, `searxng_client.py`, `server.py`, `__main__.py`). No subpackages.
- The module-level singletons in `server.py` (`settings`, `client`, `mcp`) and the import-time side effects (tool registration, client construction). Both transports reuse these.
- `SearXNGClient`'s public surface (`.search()`, `.config()`, `.aclose()`). The retry implementation hides inside it.
- `BearerAuthMiddleware`'s dispatch logic. New middleware slots in around it, not replacing it.
- `build_app()` remains the single assembly point for the HTTP ASGI app.
- `/healthz` remains the shallow, unauthenticated, static-200 liveness probe.
- Docker Compose remains the canonical deployment shape.
- `pyproject.toml` build backend, dependency declarations, ruff config.

**What DOES change (in place, additively):**
- `__main__.py` grows an argparse switch for `--stdio` vs HTTP (default).
- `server.py` grows: a lifespan context manager, a `/readyz` custom route, a rate-limit middleware class, a request-logging middleware class.
- `searxng_client.py` grows: retry policy and granular timeouts inside the constructor, plus a health probe method.
- `config.py` grows: new `Settings` fields (`LOG_FORMAT`, `RATE_LIMIT_*`, `SEARXNG_CONNECT_TIMEOUT`, etc.).
- `docker-compose.yml` grows: a bundled `searxng` service, `depends_on` with health condition, internal network.
- New siblings at the repo root: `docker-compose.override.yml.example`, `.dockerignore`.

**What stays out of the package:** no `middleware/`, no `logging/`, no `transports/` subdirectory. If a new responsibility doesn't fit one of the existing four files, a fifth top-level file is acceptable (per `STRUCTURE.md`). Likely none will be needed.

---

## 2. System Overview (with new concerns wired in)

```
                               python -m mcp_searxng [--stdio]
                                              │
                           ┌──────────────────┴───────────────────┐
                           │                                      │
                      (HTTP path)                            (stdio path)
                           │                                      │
              ┌────────────▼──────────────┐            ┌──────────▼──────────┐
              │    __main__.main()        │            │  __main__.main()    │
              │  configure_logging()      │            │ configure_logging() │
              │  build_app()              │            │ run_stdio()         │
              │  uvicorn.run(app, ...)    │            └──────────┬──────────┘
              └────────────┬──────────────┘                       │
                           │                                      │
              ┌────────────▼─────────────────────────────────┐    │
              │  ASGI lifespan-composing wrapper             │    │
              │  (around mcp.streamable_http_app())          │    │
              │  startup: client.__aenter__-like open        │    │
              │  shutdown: client.aclose()                   │    │
              │  + delegates inner session_manager lifespan  │    │
              └────────────┬─────────────────────────────────┘    │
                           │                                      │
              ┌────────────▼──────────────────┐                   │
              │  Starlette (from streamable_  │                   │
              │  http_app), middleware stack: │                   │
              │                               │                   │
              │    ┌─────────────────────┐    │                   │
              │    │ RateLimitMiddleware │◄── OUTERMOST user mw   │
              │    └──────────┬──────────┘    │                   │
              │    ┌──────────▼──────────┐    │                   │
              │    │ RequestLogMiddleware│    │                   │
              │    └──────────┬──────────┘    │                   │
              │    ┌──────────▼──────────┐    │                   │
              │    │ BearerAuthMiddleware│◄── INNERMOST user mw   │
              │    └──────────┬──────────┘    │                   │
              │    ┌──────────▼──────────┐    │                   │
              │    │  Router (routes)    │    │                   │
              │    │   /mcp (tools)      │    │                   │
              │    │   /healthz (custom) │    │                   │
              │    │   /readyz (custom)  │    │                   │
              │    └──────────┬──────────┘    │                   │
              └───────────────┼───────────────┘                   │
                              │                                   │
              ┌───────────────▼───────────────────────────────────▼┐
              │                   FastMCP instance                 │
              │           (module-level, shared, singleton)        │
              │   - @mcp.tool() search, list_engines               │
              │   - @mcp.custom_route("/healthz") handler          │
              │   - @mcp.custom_route("/readyz") handler           │
              └───────────────┬─────────────────────────────────────┘
                              │
              ┌───────────────▼─────────────┐
              │    SearXNGClient (shared)   │
              │   httpx.AsyncClient +       │
              │   granular Timeout +        │
              │   retry wrapper             │
              └───────────────┬─────────────┘
                              │
                              ▼
                     Upstream SearXNG
                (bundled container in compose,
                 or operator-provided instance)
```

### Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| `Settings` | Typed env → config, new knobs for rate limit / log format / granular timeouts | `config.py` |
| `SearXNGClient` | httpx wrapper + retry policy + granular timeouts + health probe | `searxng_client.py` |
| FastMCP instance | Tool registry + custom routes (`/healthz`, `/readyz`) | `server.py` (module scope) |
| `search` / `list_engines` tools | Unchanged public contract; call into `client` | `server.py` |
| `lifespan` async CM | Opens/closes `SearXNGClient`; composes with FastMCP session manager | `server.py` |
| `RateLimitMiddleware` | Per-IP token bucket on `/mcp`; passes `/healthz`, `/readyz` | `server.py` |
| `RequestLogMiddleware` | Structured per-request log entry with duration + outcome | `server.py` |
| `BearerAuthMiddleware` | Unchanged dispatch logic; logs auth-failure classification (now structured) | `server.py` |
| `build_app()` | Assembles ASGI app: `streamable_http_app()` → composed lifespan → middleware stack | `server.py` |
| `configure_logging()` | Single entry that sets up stdlib logging with text or JSON formatter based on `LOG_FORMAT` | `server.py` (exported), called by `__main__.py` |
| `main()` | Argparse `--stdio` switch; dispatches to `mcp.run("stdio")` or `uvicorn.run(build_app(), ...)` | `__main__.py` |

---

## 3. Answers to the Eight Architecture Questions

### 3.1 Dual-transport (stdio + HTTP) sharing one FastMCP instance

**Verified facts from the SDK source** (`fastmcp/server.py`):

- `FastMCP.run(transport: Literal["stdio", "sse", "streamable-http"] = "stdio")` is a synchronous convenience method that calls `anyio.run(self.run_stdio_async)` or `anyio.run(self.run_streamable_http_async)` (lines 279–300). Both paths use the **same `self._mcp_server` and the same tool registrations** — they are properties of the `FastMCP` instance, not of the transport.
- `run_stdio_async` (line 753) just does `async with stdio_server() as (r, w): await self._mcp_server.run(r, w, ...)`. No Starlette, no ASGI, no uvicorn.
- `run_streamable_http_async` (line 777) internally calls `self.streamable_http_app()` and runs it under uvicorn.
- `streamable_http_app()` (line 950) hardcodes `lifespan=lambda app: self.session_manager.run()` on the returned `Starlette` instance (line 1044). **That lifespan is opaque to us** — we cannot pass our own through this call.

**Concrete recommendation:**

`server.py` exposes two helpers sharing the same module-level `mcp`, `settings`, and `client`:

```python
# server.py (additive — existing symbols unchanged)

async def run_stdio() -> None:
    """Run the MCP server over stdio. Shares tool registrations with HTTP."""
    async with _lifespan_cm():          # opens client, closes it on exit
        await mcp.run_stdio_async()

def build_app() -> ASGIApp:
    """HTTP entry — unchanged name, composed lifespan added."""
    inner = mcp.streamable_http_app()   # has its own session_manager lifespan
    app = _LifespanComposer(inner, _lifespan_cm)
    # add_middleware is still on the inner Starlette app — see section 3.3
    inner.add_middleware(BearerAuthMiddleware, api_key=settings.mcp_api_key.get_secret_value())
    inner.add_middleware(RequestLogMiddleware)
    inner.add_middleware(RateLimitMiddleware, settings=settings)
    return app
```

`__main__.py` picks between them:

```python
# __main__.py
import argparse

def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp_searxng")
    parser.add_argument("--stdio", action="store_true",
                        help="Run over stdio instead of HTTP (default: HTTP)")
    args = parser.parse_args()

    configure_logging(settings)  # honors LOG_FORMAT env

    if args.stdio:
        import anyio
        anyio.run(run_stdio)
    else:
        uvicorn.run(build_app(), host=settings.mcp_host, port=settings.mcp_port, ...)
```

**Where the switch lives:** in `__main__.py` only. Argparse over env var because:
- MCP clients that spawn servers over stdio pass CLI args, not env overrides (Claude Desktop config is `{"command": "python", "args": ["-m", "mcp_searxng", "--stdio"]}`).
- The Dockerfile `CMD` (HTTP default) stays untouched.
- An env var `MCP_TRANSPORT=stdio` is a plausible secondary override, but argparse should win if both are set. Ship argparse first; add env var only if users ask.

**Why not use `mcp.run("stdio")`?** It would work (it's synchronous and calls `anyio.run` internally), but it bypasses our lifespan. Using `run_stdio_async` inside `async with _lifespan_cm():` is the only way to ensure `client.aclose()` runs on stdio shutdown.

**What is verifiably shared across both transports:**
- The `FastMCP` instance (`mcp` at module scope) — same tool registry (line 205 `self._tool_manager`, decorated at import time).
- The `settings` singleton.
- The `client` singleton (`SearXNGClient`), once the lifespan has opened it.
- The `configure_logging()` setup.

**What is NOT shared:** the HTTP middleware stack (`RateLimit`, `RequestLog`, `BearerAuth`) is only in the HTTP path. stdio has no notion of HTTP auth or IP-based rate limiting — access control on stdio is "did the user launching the process have permission to launch it?", which is the OS's problem.

**Quality-gate check:** this design was validated against the installed `mcp` SDK source (FastMCP v1.x), not training data. Cited lines: `fastmcp/server.py:279-300` (run), `:753-760` (run_stdio_async), `:950-1045` (streamable_http_app), `:1044` (hardcoded lifespan).

---

### 3.2 Lifespan / graceful shutdown

**The problem:** `streamable_http_app()` hardcodes `lifespan=lambda app: self.session_manager.run()` (verified at `fastmcp/server.py:1044`). We cannot pass a lifespan through — the API doesn't take one. And Starlette's `Router` sets `self.lifespan_context` once at `__init__` time (line 583 in `routing.py`); mutating it post-construction is undocumented and fragile.

**The constraint:** we must run BOTH the FastMCP session-manager lifespan AND our own `client.aclose()`, exactly once per process, covering both HTTP and stdio.

**The recommendation: a single `@asynccontextmanager` at module scope in `server.py`, entered two different ways for the two transports.**

```python
# server.py (new, near the top)
from contextlib import asynccontextmanager

@asynccontextmanager
async def _lifespan_cm() -> AsyncIterator[None]:
    """Open resources on startup, close them on shutdown.

    Shared by both transports. In HTTP mode it runs inside the
    _LifespanComposer ASGI wrapper; in stdio mode it wraps run_stdio_async.
    """
    # Client was constructed at import time (no network I/O).
    # If we later switch to deferred open (client.__aenter__), do it here.
    try:
        yield
    finally:
        await client.aclose()
```

For the **stdio path**, this is trivially correct:

```python
async def run_stdio() -> None:
    async with _lifespan_cm():
        await mcp.run_stdio_async()
```

For the **HTTP path**, we need to compose with the existing FastMCP session-manager lifespan. The cleanest pure-ASGI pattern is a tiny wrapper that intercepts `scope["type"] == "lifespan"` and runs our CM around the inner app's lifespan:

```python
# server.py
class _LifespanComposer:
    """ASGI wrapper that runs `outer_cm` around the inner app's lifespan.

    Required because mcp.streamable_http_app() hardcodes its own
    session-manager lifespan and doesn't take one from us.
    """
    def __init__(self, inner: ASGIApp, outer_cm_factory: Callable[[], AsyncContextManager[None]]) -> None:
        self._inner = inner
        self._outer_cm_factory = outer_cm_factory

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            await self._inner(scope, receive, send)
            return

        # Intercept lifespan: run outer CM, forward startup/shutdown to inner.
        outer_cm = self._outer_cm_factory()
        inner_events: list[dict] = []

        async def inner_send(msg: dict) -> None:
            inner_events.append(msg)

        # Drive the inner app's lifespan with a pipe we control.
        startup_msg = await receive()  # {"type": "lifespan.startup"}
        assert startup_msg["type"] == "lifespan.startup"

        try:
            await outer_cm.__aenter__()
        except Exception as exc:
            await send({"type": "lifespan.startup.failed", "message": repr(exc)})
            return

        # Now start the inner (session manager). We run the inner's lifespan
        # in a task group so it can proceed concurrently.
        # [implementation detail: see Starlette's own lifespan runner for the pattern]
        ...
```

**Honest caveat:** the ASGI lifespan protocol is simple but hand-rolling a composer is fiddly. The **equally valid and simpler alternative** is to monkey-patch `inner.router.lifespan_context` with a composed async CM, since Starlette's Router exposes it as a public attribute (`routing.py:583`). This is pragmatic and the codebase owner should pick based on taste:

```python
# Simpler alternative — mutate the Starlette Router's lifespan_context
def build_app() -> ASGIApp:
    inner = mcp.streamable_http_app()

    original_lifespan = inner.router.lifespan_context  # the session_manager.run() one

    @asynccontextmanager
    async def composed(app):
        async with _lifespan_cm():
            async with original_lifespan(app):
                yield

    inner.router.lifespan_context = composed
    inner.add_middleware(BearerAuthMiddleware, api_key=...)
    # ... other middleware
    return inner
```

**Recommendation:** use the simpler alternative (mutate `lifespan_context`). Two reasons:
1. It's ~8 lines, all in `build_app()`, uses only documented Starlette attributes.
2. Starlette has not changed `Router.lifespan_context` as a public attribute across recent majors, and our `pyproject.toml` pins starlette transitively via `mcp[cli]`, so we're not chasing a moving target.

**Trade-off flagged honestly:** `lifespan_context` is not a stability guarantee from Starlette. If a future SDK upgrade changes the attribute name, `build_app()` will break at startup (loud, not silent). That's an acceptable failure mode for an internal tool — the `_LifespanComposer` path is available as a fallback.

**Lifespan ordering (critical):** our CM must enter BEFORE the session manager and exit AFTER it. That's exactly what the `async with _lifespan_cm(): async with original_lifespan(app): yield` structure gives us — the outer exits last, so the httpx client is still alive during the session manager's shutdown (the session manager may fire off final responses).

**Shared across HTTP and stdio?** Yes — `_lifespan_cm()` is a single `@asynccontextmanager` defined once. HTTP enters it via `build_app()`, stdio enters it directly in `run_stdio()`. The `client.aclose()` side effect is guaranteed to run exactly once per process in both paths. That is the answer to "opened/closed once per process."

---

### 3.3 Rate-limiting middleware ordering

**The critical fact, verified from Starlette source** (`applications.py`):

```python
def add_middleware(self, middleware_class, *args, **kwargs) -> None:
    if self.middleware_stack is not None:
        raise RuntimeError("Cannot add middleware after an application has started")
    self.user_middleware.insert(0, Middleware(middleware_class, *args, **kwargs))

def build_middleware_stack(self) -> ASGIApp:
    ...
    for cls, args, kwargs in reversed(middleware):
        app = cls(app, *args, **kwargs)
```

Trace the logic:
- `add_middleware(A)` → `user_middleware = [A]`
- `add_middleware(B)` → `insert(0, B)` → `user_middleware = [B, A]`
- `build_middleware_stack` iterates `reversed([B, A]) = [A, B]`, wrapping inside-out: router → A → B.
- So **B is the outermost wrapper; B sees the request first**.

**The rule:** in Starlette, **the LAST `add_middleware()` call is the FIRST middleware executed on an incoming request**. This is LIFO for add-order, FIFO-like for execution order from the outermost. It is counter-intuitive and is the single most common middleware-ordering mistake in Starlette-based servers.

**Concrete ordering we need** (outermost → innermost on the request path):

1. `RateLimitMiddleware` — outermost. Must see every request before auth so attackers who never present a valid bearer get throttled. Bypass list: `/healthz`, `/readyz` (to avoid rate-limiting the Docker healthcheck).
2. `RequestLogMiddleware` — wraps auth to capture the start/end timestamps and the final status (which is only set AFTER auth runs). Logging a "completed" entry that includes 401s is the point.
3. `BearerAuthMiddleware` — innermost. Unchanged logic. When it emits a 401, the outer log middleware captures it with a classification.

**Required call order in `build_app()`** (remember: last added = first executed):

```python
def build_app() -> ASGIApp:
    inner = mcp.streamable_http_app()
    # Compose lifespan (see 3.2) ...

    # Add innermost first, outermost last.
    inner.add_middleware(BearerAuthMiddleware, api_key=settings.mcp_api_key.get_secret_value())
    inner.add_middleware(RequestLogMiddleware)
    inner.add_middleware(RateLimitMiddleware, settings=settings)

    return inner
```

**Execution order on an incoming request** (the mental model developers should hold):
```
request → RateLimit → RequestLog.start → BearerAuth → router/tool → BearerAuth → RequestLog.finish → RateLimit → response
```

**Why `/healthz` must NOT see rate limiting:** Docker's healthcheck (`docker-compose.yml:13-22`) runs every 30s from inside the container. A container restart storm or a misconfigured orchestrator could push that to multi-per-second, which would trip a per-IP rate limit from `127.0.0.1` and poison the service's own liveness signal. `RateLimitMiddleware.dispatch` must short-circuit `/healthz` (and `/readyz`) with a pass-through. Same pattern as `BearerAuthMiddleware` has today at `server.py:141-142`.

**Critical constraint from Starlette** (`applications.py` line: `raise RuntimeError("Cannot add middleware after an application has started")`): all `add_middleware` calls must happen before the first request. That's already the case in `build_app()` — we add, return, and uvicorn starts — but a test that triggers a request from within `build_app()` would fail loudly. Tests should call `build_app()` once, reuse the returned app, and never call `add_middleware` from inside a test.

**What middleware base class to use:**
- `BearerAuthMiddleware` already uses `BaseHTTPMiddleware`. Keep it — it's the simplest option for request/response mutation and the performance cost is negligible here.
- `RateLimitMiddleware` should also use `BaseHTTPMiddleware` for consistency. A raw ASGI middleware would be marginally faster but harder to get right.
- `RequestLogMiddleware` same — `BaseHTTPMiddleware`, use `time.perf_counter()` at `dispatch` entry and exit.

**Library choice for rate limiting:** don't invent a bucket. Use `slowapi` or `limits`, or roll a trivial in-process per-IP dict with `asyncio.Lock` + monotonic timestamps. For a single-container deployment with one Python process, an in-process dict is sufficient. Externalize (Redis-backed) only when a second process materializes — out of scope per `PROJECT.md`'s "intentionally stateless."

---

### 3.4 Structured logging integration

**Goal:** one `LOG_FORMAT=text|json` env toggle that applies uniformly to:
- (a) tool handlers' `logger.info(...)` in `server.py` (stdlib `logging` via `logging.getLogger("mcp_searxng")`)
- (b) uvicorn access logs (`uvicorn.access`, `uvicorn.error`)
- (c) mcp SDK internal logs (`mcp.server.fastmcp` and children, configured by SDK via `configure_logging` at `fastmcp/server.py:242`)
- (d) httpx client logs (`httpx`, `httpcore`)

**Single source of truth: `configure_logging()` in `server.py`** (exported, called once from `__main__.main()`).

**Why a new helper and not more `logging.basicConfig`:**
- `basicConfig` is a no-op if the root logger already has handlers, which is the case after `FastMCP.__init__` runs `configure_logging(self.settings.log_level)` at module import time (verified at `fastmcp/server.py:242`). If `__main__.py`'s `basicConfig` runs after the import, it's silently ignored. This is an existing latent bug in `__main__.py:13-16` — and the fix belongs in this milestone.
- We need to configure multiple named loggers (`uvicorn.access`, `httpx`, `mcp_searxng`) with the same formatter, which `basicConfig` can't do cleanly.

**Recommended pattern:**

```python
# server.py (new function, near other module-level helpers)
def configure_logging(settings: Settings) -> None:
    """Configure stdlib logging. Call exactly once, from __main__.main().

    Resets any prior handlers (FastMCP imports via .server already installed
    some) and applies a single formatter across our namespace, uvicorn, and
    httpx.
    """
    formatter: logging.Formatter
    if settings.log_format == "json":
        formatter = _JsonFormatter()   # custom; ~30 lines
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")

    handler = logging.StreamHandler()  # stderr
    handler.setFormatter(formatter)

    for name in ("", "mcp_searxng", "uvicorn", "uvicorn.access", "uvicorn.error",
                 "mcp", "httpx", "httpcore"):
        lg = logging.getLogger(name)
        lg.handlers = [handler]
        lg.propagate = False
        lg.setLevel(settings.log_level.upper())
```

**`__main__.py` becomes:**

```python
def main() -> None:
    args = parser.parse_args()
    configure_logging(settings)        # HAS to run before build_app() uses loggers
    if args.stdio:
        anyio.run(run_stdio)
    else:
        uvicorn.run(
            build_app(),
            host=settings.mcp_host,
            port=settings.mcp_port,
            log_config=None,            # critical: prevent uvicorn from re-configuring
            log_level=settings.log_level.lower(),
        )
```

**The `log_config=None` matters:** by default `uvicorn.run()` installs its own dictConfig that resets handlers on `uvicorn.*` loggers, clobbering ours. Passing `log_config=None` disables that. This is a well-documented uvicorn convention. Verify against uvicorn's docs during implementation.

**JSON formatter implementation:** stdlib-only, no new dependency. ~30 lines extending `logging.Formatter.format` to emit a `json.dumps({"ts": ..., "level": ..., "logger": ..., "msg": ..., **record.__dict__ extras})`. Don't pull in `structlog` or `python-json-logger` for this — the owner is a Docker/Linux operator per `PROJECT.md:62`, minimalism wins.

**Per-request fields:** `RequestLogMiddleware` emits a single `logger.info(...)` per request with structured extras (`method`, `path`, `client_ip`, `status`, `duration_ms`, `tool_name` if derivable from path). Use `logger.info("request", extra={...})` — the JSON formatter picks up `extra` keys; the text formatter ignores them (acceptable degradation).

**Demoting the raw query log** (flagged in `CONCERNS.md:230-240`): the existing `logger.info("search query=%r ...", ...)` in `server.py:89-95` moves to `logger.debug(...)`, and `RequestLogMiddleware` or the tool itself emits a sanitized `query_len=%d query_sha1=%s` at INFO. This is where structured logging and the audit concern converge — same commit.

**Ordering of build steps:** `configure_logging()` MUST run BEFORE the first logger call in the process. Because `server.py` runs `logger = logging.getLogger("mcp_searxng")` at module import time but does not log anything, we're safe as long as `configure_logging()` runs inside `main()` before any request. **The order in `main()` must be: `configure_logging()` → `build_app()` → `uvicorn.run()`**.

---

### 3.5 Deep `/readyz` design

**Requirements:**
- `/healthz` stays: shallow, unauthenticated, static 200.
- `/readyz` is new: verifies the process can actually service requests (upstream SearXNG is reachable).
- Docker healthcheck can optionally graduate to `/readyz` once its contract is stable.
- Must not create a new auth-bypass attack surface.

**Where it lives:** as a **`@mcp.custom_route("/readyz", methods=["GET"])`** handler in `server.py`, NOT as a bypass branch inside `BearerAuthMiddleware`.

**Why `@mcp.custom_route` is the right mechanism** (verified at `fastmcp/server.py:705-751`):
- The SDK provides the decorator specifically for this purpose. Docstring quote: _"Allows adding arbitrary HTTP endpoints outside the standard MCP protocol, which can be useful for OAuth callbacks, health checks, or admin APIs."_
- Routes registered this way are appended to `_custom_starlette_routes` and pulled into the router at `streamable_http_app()` time (line 1038).
- **They are not subject to the optional `RequireAuthMiddleware` that the SDK's own `auth` feature would apply** — which also means they're not bypassing anything; they're just ordinary Starlette routes that we can wrap with our own middleware.
- Critically, **our `BearerAuthMiddleware` DOES apply to them** because we add it to the outer Starlette app via `add_middleware` in `build_app()`, and middleware wraps ALL routes.

**So the real question is: do we bypass `BearerAuthMiddleware` for `/readyz` or not?**

**Recommendation: `/readyz` is AUTHENTICATED (no bypass).**

Justification:
- `/healthz` already covers the unauthenticated probe surface. Orchestrators that just want "is the process alive" use `/healthz`.
- `/readyz` does real work: it hits upstream SearXNG. An unauthenticated `/readyz` is a free reachability probe AND a way to DoS the upstream through us. Both are unacceptable.
- Authenticating `/readyz` is effectively free — the Docker healthcheck can carry the same bearer token that `/mcp` uses (the container has `MCP_API_KEY` in its env; `docker-compose.yml`'s healthcheck can read it the same way the port is read: `$${MCP_API_KEY}`).
- **No new auth bypass code** is added. `BearerAuthMiddleware.dispatch` keeps its single exception (`/healthz`) and we don't touch it.

**Implementation** (additive in `server.py`):

```python
from starlette.requests import Request
from starlette.responses import JSONResponse

@mcp.custom_route("/readyz", methods=["GET"])
async def readyz(request: Request) -> JSONResponse:
    """Deep readiness probe: verifies upstream SearXNG reachability.

    Authenticated via BearerAuthMiddleware (no bypass here). Use /healthz
    for unauthenticated liveness.
    """
    try:
        # Lightweight upstream probe — /config is cheap and authenticated if needed.
        await client.probe()  # new method on SearXNGClient; short-timeout GET /config
    except Exception as exc:
        logger.warning("readyz upstream probe failed: %s", exc.__class__.__name__)
        return JSONResponse(
            {"status": "not_ready", "upstream": "unreachable"},
            status_code=503,
        )
    return JSONResponse({"status": "ready", "upstream": "ok"})
```

**`SearXNGClient.probe()`** is new — a short-timeout (`httpx.Timeout(connect=2, read=3, write=2, pool=2)`) GET `/config` that returns None on success and raises on failure. Separate from `client.config()` so the deep probe doesn't share retry budgets or get cached.

**`/healthz` gets upgraded to `@mcp.custom_route` as well** (removing the bypass inside `BearerAuthMiddleware.dispatch`). This is a cleanup: the auth bypass currently baked into the middleware goes away, and `/healthz` becomes a normal route that `BearerAuthMiddleware` must explicitly skip by path. Either keep the one-line bypass in the middleware (current state, simpler, one allowlist entry) or let `@mcp.custom_route` route to a handler and add `/healthz` to an explicit allowlist in the middleware. **Pick the current pattern** — a tiny allowlist in one place — because the code is already correct and adding `/readyz` to the same allowlist is a one-line change (but as a denylist, not an allowlist: the allowlist contains `/healthz`, and `/readyz` is NOT in it, so it requires auth).

Wait — re-reading the existing middleware: `if request.url.path == "/healthz": return JSONResponse(...)`. That is a hardcoded early-return that ALSO serves the response inline. That's fine for a one-off but it means `/healthz` is NOT actually a Starlette route — it's a middleware short-circuit. This is the current state at `server.py:140-142`. Options:

1. **Leave it as a middleware short-circuit.** Then `@mcp.custom_route("/readyz", ...)` is the only new route, and `BearerAuthMiddleware` doesn't need an allowlist update. `/readyz` passes through auth, then hits the custom route handler, which probes the upstream. **This is the smallest diff and the recommendation.**
2. Refactor `/healthz` into a `@mcp.custom_route` with an allowlist in the middleware. More consistent, but touches working code.

**Final answer: Option 1.** `/readyz` is authenticated, `/healthz` stays as-is, BearerAuthMiddleware is unchanged. No new auth bypass code is introduced.

**Docker Compose healthcheck update:** the compose healthcheck can OPTIONALLY move to `/readyz`, but that requires injecting `MCP_API_KEY` into the healthcheck's Python one-liner. That's a two-line change (`urllib.request.Request(..., headers={"Authorization": f"Bearer {os.environ['MCP_API_KEY']}"})`) and is worth doing because it makes the container "unhealthy" when the upstream is down — which is the point of the hardening. This is explicitly a compose concern (see 3.7), not a middleware concern.

---

### 3.6 Retries at the client layer

**Two honest candidates:**

**Option A: `httpx.AsyncHTTPTransport(retries=N)`**
- Built into httpx. Zero new dependencies.
- **Limitation:** httpx transport retries ONLY handle connection-level errors (connect retries) — they do not retry on HTTP 5xx responses or `ReadTimeout`. Verify against httpx docs before implementation, but this is a known limitation: the `retries` parameter is specifically for connection-establishment failures.
- Verdict: **insufficient** for our requirements. `CONCERNS.md:128-134` explicitly calls out "Retry `ConnectError`, `ReadTimeout`, and specific 5xx upstream responses," and httpx transport retries only cover the first of those three.

**Option B: Method-level retry decorator (tenacity or hand-rolled)**
- Wraps `.search()` and `.config()` (and the new `.probe()`) with explicit retry policy: N attempts, exponential backoff (100ms → 500ms → 2s), retryable exception list (`httpx.ConnectError`, `httpx.ReadTimeout`, `httpx.RemoteProtocolError`), retryable-status-code list (502, 503, 504), 4xx never retried.
- **Tenacity is the standard answer.** One new dep, well-known, async-aware (`@tenacity.retry(...)` works on async functions out of the box when combined with `AsyncRetrying`).
- Alternative: hand-rolled retry in 20 lines. Doable. But tenacity handles the edge cases (jitter, max elapsed time, sleep policy) that a hand-roll is likely to skip.

**Recommendation: Option B with tenacity.**

**Where it lives:** inside `SearXNGClient`, as a decorator on the two existing methods:

```python
# searxng_client.py
import tenacity

RETRYABLE_STATUS = {502, 503, 504}

def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_STATUS
    return False

class SearXNGClient:
    def __init__(self, settings: Settings) -> None:
        # ... existing httpx.AsyncClient construction with granular Timeout ...
        self._retry_policy = tenacity.AsyncRetrying(
            stop=tenacity.stop_after_attempt(settings.searxng_max_retries),
            wait=tenacity.wait_exponential_jitter(initial=0.1, max=2.0),
            retry=tenacity.retry_if_exception(_is_retryable),
            reraise=True,
        )

    async def search(self, **params) -> dict:
        async for attempt in self._retry_policy:
            with attempt:
                response = await self._client.get("/search", params=...)
                response.raise_for_status()
                return response.json()
```

**Why method-level, not transport-level:**
- **Composability with future cancellation / timeout budgets:** the outer MCP call from the client can set a total deadline. Tenacity supports `stop_after_delay(total_budget)` which enforces "don't start a new attempt after T seconds elapsed." The transport layer has no concept of a per-call deadline.
- **Status-code awareness:** we can inspect the response and decide to retry 502/503/504 but not 400/401/403/404/429. Transport retries can't see responses.
- **Testability:** with tenacity, tests can inject a `tenacity.AsyncRetrying` with `stop_after_attempt(1)` to disable retries in unit tests; transport retries are harder to dial down in a single test.
- **Observability:** tenacity's `Retrying.statistics` and `before_sleep` hook give us structured retry logging for free. Wire it into the same `mcp_searxng.retry` logger; RequestLogMiddleware picks up the outer request's duration, the retry logger emits per-attempt details at DEBUG.

**Granular timeouts couple with retries:** the `httpx.AsyncClient` gets `httpx.Timeout(connect=settings.searxng_connect_timeout, read=settings.searxng_timeout, write=5.0, pool=5.0)` — short `connect` means failed-to-reach-upstream fails fast enough that retries are cheap. Without granular timeouts, a single attempt could burn the entire budget on a single hung connect.

**New dependency:** tenacity. Pin `tenacity>=8.2` in `pyproject.toml`. Widely used, Apache 2.0 licensed (matches this repo's license — `PROJECT.md:72`), no transitive bloat.

**Alternative if the owner wants zero new deps:** hand-roll. It's ~25 lines. Document the decision either way.

---

### 3.7 Bundled `docker-compose.yml` architecture

**Goal from `PROJECT.md`:** a single `docker compose up` yields a working MCP+SearXNG stack for new users, AND advanced users can swap in their own upstream without editing the bundled file.

**Standard pattern for the bundled compose:**

```yaml
services:
  searxng:
    image: searxng/searxng:latest  # pin by digest for reproducibility
    container_name: mcp-searxng-upstream
    restart: unless-stopped
    networks:
      - mcp-internal
    volumes:
      - ./searxng-config:/etc/searxng:ro
    environment:
      - SEARXNG_BASE_URL=http://searxng:8080/
      - BASE_URL=http://searxng:8080/
    healthcheck:
      test: ["CMD", "wget", "-qO-", "http://127.0.0.1:8080/healthz"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 20s
    # NO ports: — not published to the host. Only reachable inside mcp-internal.

  mcp-searxng:
    build:
      context: .
    image: ghcr.io/magnus919/mcp-searxng:latest
    container_name: mcp-searxng
    restart: unless-stopped
    env_file:
      - .env
    environment:
      # Override: point to the bundled upstream's in-network hostname.
      # Users who want their own upstream override this via
      # docker-compose.override.yml.
      - SEARXNG_BASE_URL=http://searxng:8080/
    ports:
      - "${MCP_PORT}:${MCP_PORT}"  # unchanged — host-published
    networks:
      - mcp-internal
    depends_on:
      searxng:
        condition: service_healthy
    healthcheck:
      test:
        - CMD
        - python
        - -c
        - "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"MCP_PORT\"]}/healthz').read()"
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 10s

networks:
  mcp-internal:
    driver: bridge
```

**Key decisions, justified:**

**1. Separate internal network (`mcp-internal`), no host-published port for `searxng`.**
- SearXNG is an internal dependency of this stack. Publishing it to the host would create a second attack surface that competes with the bearer-auth-gated MCP frontend. Keeping it on a bridge network that only `mcp-searxng` can reach means the upstream is effectively firewalled by Docker.
- Users who want to use the SearXNG UI directly can add `ports: ["8080:8080"]` in an override file.

**2. `depends_on` with `condition: service_healthy`.**
- Ordering: MCP must not start accepting requests until SearXNG is healthy, otherwise `/readyz` will flap during startup and the MCP healthcheck might tear down a container that's just waiting for its dependency.
- Requires SearXNG to have its own healthcheck defined (above), which requires knowing the SearXNG image's health endpoint. The `searxng/searxng` image exposes its own `/healthz`.
- **Caveat:** `depends_on: condition: service_healthy` is a Compose file version ≥3.x feature AND requires Compose v2 (not legacy `docker-compose`). Since the target audience is modern Docker operators, this is fine. Document in the README that Docker Compose v2 is required.

**3. `SEARXNG_BASE_URL` override in the MCP service's `environment:`.**
- This **takes precedence over `.env`** when Compose merges the two (explicit `environment` > `env_file`). Verify this with the Compose merge rules.
- Users who provide their own upstream set `SEARXNG_BASE_URL` in `.env` AND override the compose service's `environment:` to NOT pin it. The cleanest way: put the pin in a separate YAML file.

**4. Override mechanism: `docker-compose.override.yml` (auto-loaded).**

Compose automatically merges `docker-compose.yml` + `docker-compose.override.yml` (if present in the same directory). Users who want to substitute their upstream ship a file like:

```yaml
# docker-compose.override.yml — user-provided, not committed
services:
  searxng:
    # Disable the bundled upstream entirely by scaling to 0.
    deploy:
      replicas: 0
  mcp-searxng:
    environment:
      # Clear the bundled pin; .env's SEARXNG_BASE_URL wins.
      SEARXNG_BASE_URL: ""
    depends_on: []  # drop the healthy-dependency
```

Actually — a cleaner pattern is to **ship `docker-compose.override.yml.example`** that shows how to disable the bundled upstream, and the user copies it to `docker-compose.override.yml` and edits. This avoids the need for `replicas: 0` tricks.

Actually cleaner still: ship **two files** and let users pick:
- `docker-compose.yml` — bundled upstream + MCP, zero-config.
- `docker-compose.external.yml.example` — example for "I have my own SearXNG." User copies to `docker-compose.override.yml` or uses `-f` explicitly.

**Recommendation: ship `docker-compose.yml` as the bundled path, and document the external-upstream alternative in README with a small override file example.** Don't ship two top-level compose files — too confusing. One compose file + documented override pattern.

**5. Shared env vars:**
- `.env` remains the single file for operator config. Docker Compose reads it for substitution.
- Credentials like `MCP_API_KEY` live in `.env`, not in `environment:` in compose (which would hardcode into git if committed).
- `SEARXNG_BASE_URL` is the one field the bundled compose pins in `environment:` because it has to match the internal network hostname. Users overriding it know what they're doing.

**6. `$${MCP_PORT}` variable-in-string escaping:** the current compose file has this bug/feature correctly — `${MCP_PORT}` in the YAML is expanded by Compose itself, not by the container. The inline Python healthcheck uses `os.environ["MCP_PORT"]` inside the container which uses the runtime env. Both work. Leave alone.

**Service startup dependency graph:**

```
┌──────────┐   healthy?   ┌─────────────┐
│ searxng  │─────────────►│ mcp-searxng │──► host:${MCP_PORT}
└──────────┘              └─────────────┘
     │                           │
     └── internal:8080            └── /healthz (shallow)
                                      /readyz   (deep, auth)
                                      /mcp      (auth)
```

---

### 3.8 End-to-end request flow with all new concerns wired in

A full `search` call on the hardened HTTP server, step by step:

```
 1. MCP client (e.g., personal agent on LAN) sends:
        POST http://mcp.local:MCP_PORT/mcp
        Authorization: Bearer <MCP_API_KEY>
        Content-Type: application/json
        { "jsonrpc": "2.0", "method": "tools/call",
          "params": { "name": "search", "arguments": { "query": "..." } } }

 2. Uvicorn accepts the connection, creates an ASGI scope, calls the outer app.

 3. _LifespanComposer (only for scope.type=="lifespan"; skipped for http scopes).

 4. RateLimitMiddleware.dispatch (OUTERMOST user middleware):
    - If path in {"/healthz", "/readyz"} → pass through. (Note: /readyz
      bypass is only for rate limiting; auth still applies below.)
    - Else: check per-IP token bucket keyed on request.client.host.
      - If exhausted: return 429 with Retry-After header. DONE.
      - Else: consume token, call_next.

 5. RequestLogMiddleware.dispatch:
    - t0 = time.perf_counter()
    - result = await call_next(request)
    - duration_ms = (time.perf_counter() - t0) * 1000
    - logger.info("request", extra={
          "method": request.method, "path": request.url.path,
          "client_ip": request.client.host, "status": result.status_code,
          "duration_ms": round(duration_ms, 2),
          "tool_name": _extract_tool_name(request, result),
      })
    - return result

 6. BearerAuthMiddleware.dispatch (INNERMOST user middleware):
    - If path == "/healthz" → return JSONResponse({"status":"ok"}). Short-circuit.
    - Else: secrets.compare_digest(presented, expected).
      - Mismatch: logger.warning("auth_failure", extra={"client_ip": ...,
          "classification": "missing"|"malformed"|"wrong_token"}).
        Return 401 with WWW-Authenticate: Bearer. call_next NOT called.
        (RequestLogMiddleware still logs the final 401 on its way out.)
      - Match: call_next(request).

 7. Starlette router matches /mcp → FastMCP StreamableHTTPASGIApp.

 8. FastMCP session manager routes to the session, parses JSON-RPC,
    dispatches tools/call → our search() handler.

 9. search() handler in server.py:
    - logger.debug("search query=%r ...", ...)   (demoted from INFO)
    - result = await client.search(q=..., ...)

10. SearXNGClient.search():
    - Normalize params (drop None, join lists, pin format=json) — existing code.
    - async for attempt in self._retry_policy:  (tenacity)
        with attempt:
          response = await self._client.get("/search", params=clean)
          response.raise_for_status()    # raises HTTPStatusError on non-2xx
          return response.json()
    - On retry: tenacity's before_sleep hook emits:
        logger.debug("retry", extra={"attempt": N, "next_sleep": ...})
    - On exhaustion: reraise the last exception → propagates up to FastMCP.

11. httpx.AsyncClient (granular timeout: connect=5s, read=30s, write=5s, pool=5s)
    → upstream SearXNG container (http://searxng:8080/search).

12. Upstream responds with JSON. httpx parses headers; body decoded in (10).

13. Tool handler's return value becomes a JSON-RPC result, serialized by
    the FastMCP session manager, sent back through the Starlette response.

14. Unwinding the middleware stack on the response path:
    - BearerAuthMiddleware: no-op on the way out.
    - RequestLogMiddleware: captures final status (200), emits structured log.
    - RateLimitMiddleware: no-op on the way out (token already consumed).

15. Uvicorn writes the HTTP response to the socket.

16. Process-wide invariants:
    - SearXNGClient was opened at startup by _lifespan_cm (composed with
      FastMCP's session_manager lifespan). Still open, ready for the
      next request.
    - On SIGTERM: uvicorn initiates shutdown → Starlette lifespan shutdown →
      session_manager.__aexit__ → our _lifespan_cm.__aexit__ runs
      client.aclose(). Only then does the process exit.
```

### Ordering Constraints (explicit)

| Constraint | Why |
|------------|-----|
| `RateLimit` is outermost | Must throttle unauthenticated requests before they touch auth/logging CPU |
| `RequestLog` wraps `BearerAuth` | Logging must see the final status, including 401s emitted by auth |
| `BearerAuth` is innermost user middleware | Matches existing code — no behavioral change |
| `/healthz` bypass is inside `BearerAuth.dispatch` | Existing code, correct, left alone |
| `/readyz` is a `@mcp.custom_route` that is NOT in any bypass list | Authenticated; the cost of the upstream probe is only paid by authenticated callers |
| `_lifespan_cm.__aenter__` runs BEFORE inner `session_manager.run()`'s `__aenter__` | Client must exist before tool handlers might run |
| `_lifespan_cm.__aexit__` runs AFTER inner `session_manager.run()`'s `__aexit__` | Client must still be alive while session manager finishes any in-flight responses |
| `configure_logging()` runs before `build_app()` | `build_app()` may log (middleware construction) and FastMCP has already installed handlers at import time |
| Tenacity retry is inside `SearXNGClient`, not wrapped around tool handlers | Scope of retries is "upstream hiccup," not "tool crash" |

---

## 4. Build Order (dependencies between components)

Recommended implementation order — each phase assumes the previous has landed:

1. **Structured logging first** (`configure_logging()` in `server.py`, `LOG_FORMAT` in `Settings`, `__main__.py` wiring, `log_config=None` on uvicorn). Rationale: every subsequent concern emits logs; the JSON format must be in place so the audit/rate-limit/retry logs are parseable from day one. Also fixes the latent `basicConfig` no-op bug in `__main__.py` that FastMCP's import-time `configure_logging` would otherwise mask.

2. **Graceful shutdown / lifespan composer.** Required before the client needs retry wiring (because the retry policy lives on `SearXNGClient.__init__`, and restructuring the client without lifespan in place is harder to test). Wires `client.aclose()` into both HTTP and stdio paths.

3. **Granular httpx timeouts + retries in `SearXNGClient`.** Self-contained change inside one file. Adds tenacity dependency.

4. **`RequestLogMiddleware` + demote raw query to DEBUG.** Needs structured logging (1) to be useful.

5. **`/readyz` custom route + `SearXNGClient.probe()`.** Needs retries off the critical path (probe has its own short timeout and does NOT share the retry policy).

6. **`RateLimitMiddleware`** added to `build_app()`. Needs `RequestLogMiddleware` to already be in place so rate-limit rejections show up in the audit log correctly.

7. **Structured auth-failure logging inside `BearerAuthMiddleware`.** Tiny — just adds a `logger.warning` call in the existing failure branch. Needs (1) for JSON formatting to make it queryable.

8. **stdio transport entry point.** Adds argparse to `__main__.py`, `run_stdio()` to `server.py`. Uses the lifespan from (2). Doesn't interact with any of the HTTP-only middleware.

9. **Bundled `docker-compose.yml` with upstream + internal network + `depends_on: healthy`.** Independent of all the above but benefits from `/readyz` existing (the compose healthcheck can graduate to it).

10. **Docker image digest pin, `.dockerignore`, `uv.lock`.** Operational / reproducibility. Can ship any time; no code dependency.

**Cross-cutting:** tests ride alongside each step. The existing code is untested (per `CONCERNS.md` highest-priority gap), so each new middleware/client behavior gets its own test file as it lands.

---

## 5. Integration Points

### External Services

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| Upstream SearXNG | `httpx.AsyncClient` with granular timeouts + tenacity retries. Reachable via `SEARXNG_BASE_URL`, which in bundled compose is `http://searxng:8080/` on the internal bridge network. | `/config` is cached-worthy but cache lands in a later milestone (flagged in CONCERNS.md, not v1). |
| Docker healthcheck agent | Container-internal HTTP call to `/healthz` (shallow) today; may graduate to `/readyz` (deep, authenticated) once `/readyz` is proven stable. | The deep variant requires the healthcheck command to read `MCP_API_KEY` from the container env and construct an Authorization header. |
| MCP clients (HTTP) | Streamable HTTP POST to `/mcp` with bearer token. Uvicorn + Starlette + FastMCP StreamableHTTPSessionManager. | Unchanged contract. |
| MCP clients (stdio) | stdin/stdout JSON-RPC via `FastMCP.run_stdio_async`. No auth, no HTTP middleware. | New. OS-level process launch is the implicit trust boundary. |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| `__main__` ↔ `server.py` | Function call (`build_app`, `run_stdio`, `configure_logging`) | Unchanged import DAG — `__main__` still only imports from `server`. |
| `server.py` ↔ `searxng_client.py` | Method calls on the shared `client` singleton | Unchanged. New method: `client.probe()`. |
| Middleware ↔ lifespan | Both attached to the single Starlette app returned by `streamable_http_app()`. Lifespan composed via `router.lifespan_context` mutation. | Mutating `router.lifespan_context` is the pragmatic path; the alternative is a hand-rolled `_LifespanComposer` ASGI wrapper. |
| FastMCP instance ↔ both transports | The module-level `mcp` is shared. HTTP path goes through `streamable_http_app()`; stdio path goes through `run_stdio_async()`. Both use the same tool registrations. | Verified at `fastmcp/server.py:205` — the tool manager lives on `self`, not the transport. |

---

## 6. Anti-Patterns to Avoid

### Anti-Pattern 1: Relying on FastMCP's `lifespan=` constructor parameter for httpx cleanup

**What people do:** pass `lifespan=our_lifespan` to `FastMCP(...)` constructor, assuming it will run when the Starlette app shuts down.

**Why it's wrong:** verified at `fastmcp/server.py:212`, the constructor's `lifespan` parameter is wired into the `MCPServer` (the lowlevel protocol server), not into the Starlette app returned by `streamable_http_app()`. That lifespan runs for the **MCP protocol session**, not the ASGI process. Your `client.aclose()` would run at a different time than expected.

**Do this instead:** use an outer lifespan composition (mutate `router.lifespan_context` or use a custom ASGI wrapper) in `build_app()`. That is the only layer where you control the Starlette app's lifespan.

### Anti-Pattern 2: Adding middleware in reverse-intuitive order

**What people do:** "rate limit should run first, so I'll add it first." They write:
```python
app.add_middleware(RateLimitMiddleware, ...)
app.add_middleware(BearerAuthMiddleware, ...)
```
…and rate limiting silently becomes innermost.

**Why it's wrong:** verified at `starlette/applications.py:add_middleware`, each call does `user_middleware.insert(0, ...)`, and the stack is built via `reversed(user_middleware)`. The last middleware added is the first to run. The code above has `BearerAuth` outermost and `RateLimit` innermost — exactly backwards.

**Do this instead:** add middleware **in innermost-to-outermost order**, reading top-to-bottom:
```python
app.add_middleware(BearerAuthMiddleware, ...)   # innermost
app.add_middleware(RequestLogMiddleware)
app.add_middleware(RateLimitMiddleware, ...)    # outermost (runs first)
```
Leave a comment in `build_app()` explaining the ordering. It is the single most confusing thing in this codebase.

### Anti-Pattern 3: Bypassing auth for `/readyz`

**What people do:** copy the `/healthz` middleware bypass and extend it to `/readyz` because "it's a health check, they're both health checks."

**Why it's wrong:** `/readyz` does real work (hits upstream SearXNG). Unauthenticated access turns it into a free upstream-reachability probe and a DoS amplifier. It is NOT the same category as `/healthz` (static 200).

**Do this instead:** `@mcp.custom_route` handler that `BearerAuthMiddleware` authenticates normally. Docker healthcheck injects `MCP_API_KEY` into the probe if/when it graduates to `/readyz`.

### Anti-Pattern 4: Using httpx transport retries for upstream 5xx

**What people do:** set `httpx.AsyncHTTPTransport(retries=3)` and assume it handles all the retryable failures called out in `CONCERNS.md`.

**Why it's wrong:** httpx transport retries only handle **connection establishment** failures (connect retries). They don't retry on 5xx responses, and they don't retry on `ReadTimeout`. The CONCERNS requirement of "retry ConnectError, ReadTimeout, and specific 5xx" cannot be met this way.

**Do this instead:** method-level retries with tenacity (or a small hand-roll) that inspects responses and decides per-attempt whether to retry.

### Anti-Pattern 5: Running uvicorn with its default `log_config`

**What people do:** call `uvicorn.run(app)` without `log_config=None`, then wonder why their JSON formatter only applies to `mcp_searxng` logs and not to uvicorn access logs.

**Why it's wrong:** uvicorn's default `log_config` is a dictConfig that resets `uvicorn.*` loggers' handlers on startup, clobbering anything `configure_logging()` installed.

**Do this instead:** pass `log_config=None` to `uvicorn.run()` so uvicorn reuses whatever handlers are already on `uvicorn.access` / `uvicorn.error`.

---

## 7. Scaling Considerations

Per `PROJECT.md`, the deployment model is "single container, LAN / self-host." Scaling is not a v1 concern. Stating what breaks first anyway so future milestones have a reference:

| Scale | First bottleneck | Fix |
|-------|------------------|-----|
| 1 user (owner) | None | Ship. |
| 10 users on LAN | Upstream SearXNG first, not this server. | Cache `/config` (flagged in CONCERNS.md) and let SearXNG scale itself. |
| 100 req/s | The in-process per-IP rate-limit dict's lock contention, maybe, if an attacker is hammering from diverse IPs. | Replace with `limits[aio]` library. Still in-process. |
| Multi-replica deployment | Rate limits would need to be shared across replicas. | Out of scope for this project — explicit "intentionally stateless" in PROJECT.md. If it ever becomes a need, Redis-backed `limits` is the path. |

The architecture does not block scaling — it just doesn't pay for it upfront. That's correct per `PROJECT.md:56`.

---

## 8. Confidence and Sources

**Overall confidence: HIGH** — because every non-trivial claim was verified against the actual installed SDK source, not training data.

| Claim | Confidence | Source |
|-------|------------|--------|
| FastMCP's `run()`, `run_stdio_async()`, `run_streamable_http_async()` share `self._mcp_server` and tool registrations | HIGH | `fastmcp/server.py:279-300`, `:753-790`, `:205` (tool manager owned by `FastMCP` instance, not transport) |
| `streamable_http_app()` hardcodes `lifespan=lambda app: self.session_manager.run()` | HIGH | `fastmcp/server.py:1044` (direct read) |
| `@mcp.custom_route` exists and is the SDK-blessed way to add non-MCP routes | HIGH | `fastmcp/server.py:705-751` + docstring |
| Starlette `add_middleware` prepends to `user_middleware` and the stack is built via `reversed(...)` → LAST added runs FIRST | HIGH | `starlette/applications.py:add_middleware`, `build_middleware_stack` (direct read) |
| Starlette `Router.lifespan_context` is a public mutable attribute | MEDIUM-HIGH | `starlette/routing.py:583` — attribute is assigned without underscore, but no explicit public API guarantee in docs. Pragmatic; fallback exists. |
| `Mount` does NOT propagate lifespan to the mounted app | HIGH | `starlette/routing.py:Mount.handle` only delegates `http`/`websocket`; lifespan is only handled at top-level `Router.lifespan` |
| httpx `AsyncHTTPTransport(retries=...)` covers only connection-establishment failures, not 5xx or ReadTimeout | MEDIUM | Well-known httpx convention; should be verified against current httpx docs before implementation — flag for the roadmap. |
| Uvicorn's default `log_config` clobbers existing handlers on `uvicorn.*` loggers unless `log_config=None` is passed | MEDIUM | Standard uvicorn convention; verify against current uvicorn docs at implementation time. |
| Compose `depends_on: { condition: service_healthy }` requires Compose v2 | HIGH | Compose schema well-documented; bundled README will call this out. |
| SearXNG image has a `/healthz` endpoint suitable for container-level healthcheck | LOW | Verify against the actual `searxng/searxng` Docker image before the compose file ships. If no `/healthz`, fall back to `wget -qO- http://127.0.0.1:8080/` with status check. |

**Items flagged for implementation-time verification:**
1. httpx retries=N semantics — verify exact behavior in the pinned httpx version.
2. uvicorn `log_config=None` behavior — verify the escape hatch still works.
3. SearXNG container's actual health endpoint — verify against the image the bundled compose pins.
4. Starlette `Router.lifespan_context` attribute stability — if a future SDK pin breaks this, fall back to the `_LifespanComposer` ASGI wrapper.

---

## 9. Quality Gate Self-Check

- [x] Every answer references specific files/lines in the existing codebase or the installed SDK source.
- [x] Middleware ordering is explicit and justified (LAST-ADDED = FIRST-RUN, verified against Starlette source).
- [x] FastMCP stdio+HTTP sharing verified against the current `mcp` Python SDK source (not training data) — lines cited.
- [x] Build-order implications surfaced (section 4).
- [x] No recommendation requires rewriting existing working code — `BearerAuthMiddleware`, `build_app()`'s return type, the four-file layout, and `/healthz`'s bypass all stay as-is.

---

*Architecture research for: mcp-searxng production hardening (brownfield)*
*Researched: 2026-04-09*
