"""FastMCP server exposing SearXNG search as MCP tools over Streamable HTTP."""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

import structlog
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from .config import Settings
from .searxng_client import SearXNGClient

logger = structlog.get_logger("mcp_searxng")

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
    time_range: Literal["day", "month", "year"] | None = None,
    safesearch: Literal[0, 1, 2] | None = None,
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

    Args:
        query: The search query string. Supports SearXNG operators like
            `site:github.com foo` or `!bang` engine shortcuts.
        categories: Restrict to one or more categories. Omit to use the
            instance's default categories.
        engines: Query only these engines (e.g. `["duckduckgo", "bing"]`).
            Use `list_engines` to discover what this instance has
            configured.
        language: Language/locale code such as `en`, `en-US`, or `auto`.
        pageno: 1-indexed page number for pagination.
        time_range: Restrict to results from the past `day`, `month`, or
            `year`. Not every engine honors this.
        safesearch: Filter level. `0` = off, `1` = moderate, `2` = strict.
    """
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


class BearerAuthMiddleware(BaseHTTPMiddleware):
    """Require `Authorization: Bearer <MCP_API_KEY>` on every request.

    `/healthz` is allowed through without authentication so Docker and
    other orchestrators can probe liveness without holding the secret.
    The token comparison uses `secrets.compare_digest` to avoid leaking
    timing information.
    """

    def __init__(self, app: ASGIApp, api_key: str) -> None:
        super().__init__(app)
        self._expected_token = api_key

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        if request.url.path == "/healthz":
            return JSONResponse({"status": "ok"})

        auth_header = request.headers.get("authorization", "")
        parts = auth_header.split(" ", 1)
        if (
            len(parts) != 2
            or parts[0].lower() != "bearer"
            or not secrets.compare_digest(parts[1], self._expected_token)
        ):
            return JSONResponse(
                {"error": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)


def build_app() -> ASGIApp:
    """Build the ASGI app: FastMCP's Streamable HTTP app + auth middleware."""
    app = mcp.streamable_http_app()

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def composed(a: ASGIApp) -> AsyncIterator[None]:
        async with _lifespan_cm(), original_lifespan(a):
            yield

    app.router.lifespan_context = composed
    app.add_middleware(
        BearerAuthMiddleware,
        api_key=get_settings().mcp_api_key.get_secret_value(),
    )
    return app
