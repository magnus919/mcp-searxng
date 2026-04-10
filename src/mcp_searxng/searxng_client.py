"""Thin async HTTP client wrapping the SearXNG search API."""

from __future__ import annotations

from typing import Any

import httpx
import stamina

from .config import Settings


def _is_retryable(exc: Exception) -> bool:
    """Return True for transient errors that should be retried.

    Retries: ConnectError, ReadTimeout, RemoteProtocolError, and
    HTTPStatusError where the upstream returned 502, 503, or 504.
    Never retries 4xx.
    """
    if isinstance(exc, (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {502, 503, 504}
    return False


class SearXNGClient:
    """Async client for the two SearXNG endpoints this server exposes.

    Wraps an `httpx.AsyncClient` configured from `Settings`. Forces
    `format=json` on every search call and converts list parameters
    (`categories`, `engines`, etc.) into the comma-separated strings
    that SearXNG expects.

    Transient errors (ConnectError, ReadTimeout, RemoteProtocolError,
    502/503/504) are retried with exponential backoff via stamina.
    4xx errors fail immediately.
    """

    def __init__(self, settings: Settings) -> None:
        auth: tuple[str, str] | None = None
        if settings.searxng_username and settings.searxng_password is not None:
            auth = (
                settings.searxng_username,
                settings.searxng_password.get_secret_value(),
            )

        self._client = httpx.AsyncClient(
            base_url=settings.searxng_base_url.rstrip("/"),
            timeout=httpx.Timeout(
                connect=settings.searxng_connect_timeout,
                read=settings.searxng_read_timeout,
                write=settings.searxng_write_timeout,
                pool=settings.searxng_pool_timeout,
            ),
            headers={"User-Agent": settings.searxng_user_agent},
            auth=auth,
            follow_redirects=False,
        )
        self._max_retries = settings.searxng_max_retries

    async def _get_with_retry(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET with retry for transient errors. 4xx fails immediately."""
        async for attempt in stamina.retry_context(
            on=_is_retryable,
            attempts=self._max_retries,
            timeout=None,
        ):
            with attempt:
                response = await self._client.get(path, params=params or None)
                response.raise_for_status()
                return response.json()

    async def search(self, **params: Any) -> dict[str, Any]:
        """Call SearXNG `/search` and return the parsed JSON body.

        `None` values are dropped before sending so unset optional
        arguments don't become empty query parameters. List values are
        joined with commas. `format` is always `json`.

        Transient errors (ConnectError, ReadTimeout, RemoteProtocolError,
        502/503/504) are retried with exponential backoff. 4xx errors
        fail immediately.
        """
        clean: dict[str, Any] = {}
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, list):
                clean[key] = ",".join(str(item) for item in value)
            else:
                clean[key] = value
        clean["format"] = "json"

        return await self._get_with_retry("/search", clean)

    async def config(self) -> dict[str, Any]:
        """Call SearXNG `/config` and return the parsed JSON body.

        The response describes the engines, categories, and defaults
        configured on this specific SearXNG instance.

        Transient errors are retried with exponential backoff.
        """
        return await self._get_with_retry("/config", {})

    async def probe(self) -> bool:
        """Lightweight upstream reachability check for /readyz.

        Single-shot GET to /config with a short independent timeout.
        Does NOT use retry machinery or the total budget -- the probe
        answers "is upstream reachable RIGHT NOW", not "can we eventually
        reach upstream".

        Returns True if upstream responds with 2xx, False otherwise.
        """
        try:
            response = await self._client.get(
                "/config",
                timeout=httpx.Timeout(5.0),
            )
            return response.status_code < 400
        except httpx.HTTPError:
            return False

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()
