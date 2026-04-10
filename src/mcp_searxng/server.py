"""FastMCP server exposing SearXNG search as MCP tools over Streamable HTTP."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

import structlog
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import Settings
from .searxng_client import SearXNGClient

logger = structlog.get_logger("mcp_searxng")

_LANGUAGE_RE = re.compile(r"^[a-zA-Z]{2}(-[a-zA-Z]{2,})?$|^auto$")

_settings: Settings | None = None
_client: SearXNGClient | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def get_client() -> SearXNGClient:
    global _client
    if _client is None:
        _client = SearXNGClient(get_settings())
    return _client


@asynccontextmanager
async def _lifespan_cm() -> AsyncIterator[None]:
    """Open resources on startup, close them on shutdown."""
    client = get_client()
    logger.info("server_startup")
    try:
        yield
    finally:
        await client.aclose()
        logger.info("server_shutdown")


mcp = FastMCP(
    name="mcp-searxng",
    instructions=(
        "Search the web through a SearXNG instance. "
        "Call `search` to run a query. Call `list_engines` first if you "
        "need to know which engines or categories this specific instance "
        "supports before narrowing a search."
    ),
)


Category = Literal[
    "general",
    "images",
    "videos",
    "news",
    "map",
    "music",
    "it",
    "science",
    "files",
    "social_media",
]


@mcp.tool()
async def search(
    query: str,
    categories: list[Category] | None = None,
    engines: list[str] | None = None,
    language: str | None = None,
    pageno: int = 1,
    time_range: Literal["day", "week", "month", "year"] | None = None,
    safesearch: Literal[0, 1, 2] | None = None,
    timeout_limit: float | None = None,
) -> dict[str, Any]:
    """Search the web via the configured SearXNG instance.

    Returns the parsed SearXNG JSON response, which typically includes:

    - `results`: list of result objects with `url`, `title`, `content`,
      `engine`, `score`, and (depending on the engine) fields like
      `publishedDate`, `thumbnail`, `img_src`.
    - `infoboxes`: rich summary cards (e.g. Wikipedia-style panels).
    - `answers`: direct answers when the instance can produce them.
    - `suggestions`: related queries SearXNG thinks might be useful.
    - `corrections`: spelling corrections.
    - `unresponsive_engines`: engines that failed or timed out on this
      query, as pairs of `[engine_name, reason]`.
    - `number_of_results`: approximate total across engines.
    - `query`: the query string as interpreted by SearXNG (after expansion).

    Args:
        query: The search query string. Supports SearXNG inline syntax:
            `!bang` redirects to an engine (e.g. `!ddg python`),
            `!!bang` same but opens in new tab,
            `:lang` overrides language (e.g. `python :fr`),
            `<N` limits results per engine (e.g. `python <3`).
            Also supports operators like `site:github.com foo`.
        categories: Restrict to one or more categories. Omit to use the
            instance's default categories.
        engines: Query only these engines (e.g. `["duckduckgo", "bing"]`).
            Use `list_engines` to discover what this instance has
            configured.
        language: Language/locale code such as `en`, `en-US`, or `auto`.
        pageno: 1-indexed page number for pagination.
        time_range: Restrict to results from the past `day`, `week`,
            `month`, or `year`. Not every engine honors this.
        safesearch: Filter level. `0` = off, `1` = moderate, `2` = strict.
        timeout_limit: Maximum time in seconds that SearXNG should wait
            for engines to respond. Advisory -- SearXNG may still return
            partial results if some engines are slower.
    """
    # --- Input validation (before any upstream call) ---
    max_len = get_settings().query_max_length
    if len(query) > max_len:
        raise ValueError(f"Query length {len(query)} exceeds maximum allowed length of {max_len}")
    if language is not None and not _LANGUAGE_RE.match(language):
        raise ValueError(
            f"Invalid language code '{language}': expected a pattern like 'en', 'en-US', or 'auto'"
        )

    logger.info(
        "search",
        query_len=len(query),
        query_sha1=hashlib.sha1(query.encode()).hexdigest()[:12],
        categories=categories,
        engines=engines,
        pageno=pageno,
    )
    logger.debug("search", query=query)
    budget = get_settings().searxng_total_budget
    return await asyncio.wait_for(
        get_client().search(
            q=query,
            categories=categories,
            engines=engines,
            language=language,
            pageno=pageno,
            time_range=time_range,
            safesearch=safesearch,
            timeout_limit=timeout_limit,
        ),
        timeout=budget,
    )


@mcp.tool()
async def list_engines() -> dict[str, Any]:
    """List engines and categories available on the configured SearXNG instance.

    Returns the instance's `/config` response, which describes:

    - `engines`: every configured engine with its categories, shortcut,
      paging support, time-range support, language support, and whether
      it's currently enabled.
    - `categories`: category names recognized by this instance.
    - `default_locale`, `default_doi_resolver`, `safe_search` default,
      `autocomplete` provider, and other instance-level defaults.

    Call this before `search` when you need to know which engines or
    categories this specific SearXNG instance supports, so you can pass
    valid values to `search`'s `engines` or `categories` arguments.
    """
    budget = get_settings().searxng_total_budget
    return await asyncio.wait_for(
        get_client().config(),
        timeout=budget,
    )


# ---------------------------------------------------------------------------
# Pure ASGI helpers
# ---------------------------------------------------------------------------


async def _send_json(
    send: Send, status: int, body: dict, extra_headers: list[list[bytes]] | None = None
) -> None:
    """Send a JSON error response in pure ASGI. Used by middleware short-circuits."""
    payload = json.dumps(body).encode()
    headers: list[list[bytes]] = [
        [b"content-type", b"application/json"],
        [b"content-length", str(len(payload)).encode()],
    ]
    if extra_headers:
        headers.extend(extra_headers)
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": payload})


# ---------------------------------------------------------------------------
# Rate limiter
# ---------------------------------------------------------------------------


class TokenBucket:
    """Per-key token bucket for rate limiting.

    Asyncio is single-threaded so no locks are needed. Stale entries
    are pruned when the bucket dict exceeds 10000 keys to prevent
    unbounded memory growth.
    """

    _MAX_KEYS = 10_000
    _PRUNE_AGE = 120.0  # seconds

    def __init__(self, rate: float, capacity: int) -> None:
        self._rate = rate  # tokens per second
        self._capacity = capacity  # max burst
        self._tokens: dict[str, float] = defaultdict(lambda: float(capacity))
        self._last: dict[str, float] = {}

    def consume(self, key: str) -> bool:
        now = time.monotonic()
        if len(self._last) > self._MAX_KEYS:
            self._prune(now)
        last = self._last.get(key, now)
        elapsed = now - last
        self._last[key] = now
        tokens = min(self._capacity, self._tokens[key] + elapsed * self._rate)
        if tokens >= 1.0:
            self._tokens[key] = tokens - 1.0
            return True
        self._tokens[key] = tokens
        return False

    def _prune(self, now: float) -> None:
        stale = [k for k, t in self._last.items() if now - t > self._PRUNE_AGE]
        for k in stale:
            del self._last[k]
            self._tokens.pop(k, None)


# ---------------------------------------------------------------------------
# Middleware classes (pure ASGI)
# ---------------------------------------------------------------------------


class RequestLogMiddleware:
    """Pure ASGI middleware that logs every HTTP request with its final status.

    Wraps the send callable to intercept http.response.start and capture
    the status code. Logs after the response completes.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.monotonic()
        status_code = 0

        async def send_wrapper(message: dict) -> None:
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


class OriginMiddleware:
    """Pure ASGI middleware validating Origin header per MCP spec 2025-03-26.

    - No Origin header: allowed (non-browser MCP clients)
    - Origin present + in allowlist: allowed
    - Origin present + NOT in allowlist: 403
    - MCP_ALLOWED_ORIGINS=["*"]: all origins allowed
    """

    def __init__(self, app: ASGIApp, allowed_origins: list[str]) -> None:
        self.app = app
        self._allow_all = "*" in allowed_origins
        self._allowed = frozenset(o for o in allowed_origins if o != "*")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        origin = headers.get(b"origin")

        if origin is None:
            await self.app(scope, receive, send)
            return

        origin_str = origin.decode("latin-1")

        if self._allow_all or origin_str in self._allowed:
            await self.app(scope, receive, send)
            return

        # Origin mismatch -> 403 + audit log (per D-11/SEC-06)
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        logger.warning(
            "auth_failure",
            client_ip=client_ip,
            reason="origin_mismatch",
            origin=origin_str,
        )
        await _send_json(send, 403, {"error": "origin_not_allowed"})


class RateLimitMiddleware:
    """Pure ASGI per-IP rate limiter using a token bucket.

    /healthz and /readyz are exempt from rate limiting.
    """

    _EXEMPT_PATHS: frozenset[str] = frozenset({"/healthz", "/readyz"})

    def __init__(self, app: ASGIApp, rate_limit_per_minute: int = 60) -> None:
        self.app = app
        self._bucket = TokenBucket(
            rate=rate_limit_per_minute / 60.0,
            capacity=rate_limit_per_minute,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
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
            await _send_json(
                send,
                429,
                {"error": "rate_limit_exceeded"},
                extra_headers=[[b"retry-after", b"60"]],
            )
            return

        await self.app(scope, receive, send)


class BearerAuthMiddleware:
    """Pure ASGI bearer-token auth middleware.

    /healthz is allowed without authentication (Docker/orchestrator probes).
    /readyz requires authentication (REL-06).
    Token comparison uses secrets.compare_digest for timing safety.
    Auth failures emit structured audit log with classification (SEC-06).
    """

    _UNAUTHENTICATED_PATHS: frozenset[str] = frozenset({"/healthz"})

    def __init__(self, app: ASGIApp, api_key: str) -> None:
        self.app = app
        self._expected_token = api_key

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        # /healthz bypasses auth entirely
        if path in self._UNAUTHENTICATED_PATHS:
            await _send_json(send, 200, {"status": "ok"})
            return

        # Extract and validate bearer token
        headers = dict(scope.get("headers", []))
        auth = headers.get(b"authorization", b"").decode("latin-1")
        parts = auth.split(" ", 1)

        client = scope.get("client")
        client_ip = client[0] if client else "unknown"

        if len(parts) != 2 or parts[0].lower() != "bearer":
            # Classify failure
            reason = "missing" if not auth else "malformed"
            logger.warning("auth_failure", client_ip=client_ip, reason=reason)
            await _send_json(
                send,
                401,
                {"error": "unauthorized"},
                extra_headers=[[b"www-authenticate", b"Bearer"]],
            )
            return

        if not secrets.compare_digest(parts[1], self._expected_token):
            logger.warning("auth_failure", client_ip=client_ip, reason="wrong_token")
            await _send_json(
                send,
                401,
                {"error": "unauthorized"},
                extra_headers=[[b"www-authenticate", b"Bearer"]],
            )
            return

        await self.app(scope, receive, send)


# ---------------------------------------------------------------------------
# /readyz route handler
# ---------------------------------------------------------------------------


async def _readyz(request: Request) -> JSONResponse:
    """Deep health check -- probes upstream SearXNG reachability."""
    try:
        ok = await get_client().probe()
        if ok:
            return JSONResponse({"status": "ok"}, status_code=200)
        return JSONResponse({"status": "upstream_unreachable"}, status_code=503)
    except Exception:
        return JSONResponse({"status": "upstream_unreachable"}, status_code=503)


# ---------------------------------------------------------------------------
# App builder
# ---------------------------------------------------------------------------


def build_app() -> ASGIApp:
    """Build the ASGI app: FastMCP Streamable HTTP + middleware stack.

    Middleware execution order (outermost to innermost):
      RequestLogMiddleware -> OriginMiddleware -> RateLimitMiddleware -> BearerAuthMiddleware -> app

    add_middleware prepends, so calls are in REVERSE execution order.
    """
    settings = get_settings()
    app = mcp.streamable_http_app()

    # Compose lifespan (existing pattern)
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def composed(a: ASGIApp) -> AsyncIterator[None]:
        async with _lifespan_cm(), original_lifespan(a):
            yield

    app.router.lifespan_context = composed

    # Add /readyz route BEFORE middleware (routes live on the inner router)
    app.routes.append(Route("/readyz", _readyz, methods=["GET"]))

    # Middleware: add_middleware PREPENDS, so call order is REVERSED from execution order.
    # Execution order: RequestLog -> Origin -> RateLimit -> BearerAuth -> app
    app.add_middleware(
        BearerAuthMiddleware,
        api_key=settings.mcp_api_key.get_secret_value(),
    )
    app.add_middleware(
        RateLimitMiddleware,
        rate_limit_per_minute=settings.rate_limit_per_minute,
    )
    app.add_middleware(
        OriginMiddleware,
        allowed_origins=settings.mcp_allowed_origins,
    )
    app.add_middleware(RequestLogMiddleware)
    return app
