"""Tool guardrail and reliability tests covering TEST-07, REL-03."""

from __future__ import annotations

import asyncio
import inspect
import time

import httpx
import pytest
import respx

import mcp_searxng.server as srv
from mcp_searxng.config import Settings
from mcp_searxng.searxng_client import SearXNGClient
from mcp_searxng.server import search

FORBIDDEN_PARAMS = {"enabled_plugins", "autocomplete", "image_proxy", "theme"}
EXPECTED_PARAMS = {
    "query",
    "categories",
    "engines",
    "language",
    "pageno",
    "time_range",
    "safesearch",
    "timeout_limit",
}


def test_search_signature_excludes_forbidden_params():
    """TEST-07: UI-only SearXNG params must NOT appear in the search tool signature.

    These params have zero effect on the JSON response (verified against SearXNG
    source). Exposing them would mislead LLM consumers and expand the test surface
    for no benefit. FastMCP silently strips extra params, so the type signature
    is the only guardrail -- this test enforces it.
    """
    sig = inspect.signature(search)
    param_names = set(sig.parameters.keys())
    for forbidden in FORBIDDEN_PARAMS:
        assert forbidden not in param_names, (
            f"'{forbidden}' must NOT be a parameter of the search tool"
        )


def test_search_signature_includes_expected_params():
    """Positive check: all documented search params are present."""
    sig = inspect.signature(search)
    param_names = set(sig.parameters.keys())
    for expected in EXPECTED_PARAMS:
        assert expected in param_names, f"'{expected}' is missing from the search tool signature"


# --- REL-03: Total budget timeout ---


@respx.mock
async def test_total_budget_timeout():
    """Total budget exceeded raises TimeoutError within ~budget seconds (REL-03).

    Uses a slow upstream mock that sleeps 10s per request with a 2s total budget.
    The asyncio.wait_for in server.py should cancel the coroutine at ~2s.
    """
    settings = Settings(
        searxng_base_url="http://searxng.test",
        mcp_api_key="test-key",
        searxng_total_budget=2.0,
        searxng_read_timeout=15.0,
        searxng_max_retries=5,
    )

    srv._settings = settings
    srv._client = SearXNGClient(settings)

    async def slow_response(request):
        await asyncio.sleep(10)
        return httpx.Response(200, json={"results": []})

    respx.get("http://searxng.test/search").mock(side_effect=slow_response)

    start = time.monotonic()
    with pytest.raises((asyncio.TimeoutError, TimeoutError)):
        await srv.search(query="test")
    elapsed = time.monotonic() - start

    assert elapsed < 5.0, f"Expected timeout within ~2s but took {elapsed:.1f}s"
    assert elapsed >= 1.5, f"Timed out too fast ({elapsed:.1f}s), budget not applied"

    srv._settings = None
    srv._client = None
