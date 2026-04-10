"""Thin async HTTP client wrapping the SearXNG search API."""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class SearXNGClient:
    """Async client for the two SearXNG endpoints this server exposes.

    Wraps an `httpx.AsyncClient` configured from `Settings`. Forces
    `format=json` on every search call and converts list parameters
    (`categories`, `engines`, etc.) into the comma-separated strings
    that SearXNG expects.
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
            timeout=settings.searxng_timeout,
            headers={"User-Agent": settings.searxng_user_agent},
            auth=auth,
            follow_redirects=True,
        )

    async def search(self, **params: Any) -> dict[str, Any]:
        """Call SearXNG `/search` and return the parsed JSON body.

        `None` values are dropped before sending so unset optional
        arguments don't become empty query parameters. List values are
        joined with commas. `format` is always `json`.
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

        response = await self._client.get("/search", params=clean)
        response.raise_for_status()
        return response.json()

    async def config(self) -> dict[str, Any]:
        """Call SearXNG `/config` and return the parsed JSON body.

        The response describes the engines, categories, and defaults
        configured on this specific SearXNG instance.
        """
        response = await self._client.get("/config")
        response.raise_for_status()
        return response.json()

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()
