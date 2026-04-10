"""Search feature and input validation tests (SEARCH-01, SEARCH-02, SEC-07, SEC-09)."""

from __future__ import annotations

import httpx
import pytest
import respx
import stamina

import mcp_searxng.server as srv
from mcp_searxng.config import Settings
from mcp_searxng.searxng_client import SearXNGClient

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BASE = "http://searxng.test"
_SETTINGS_KWARGS = {"searxng_base_url": _BASE, "mcp_api_key": "test-key", "_env_file": None}
_EMPTY_RESPONSE = {"results": []}


def _setup(settings: Settings) -> None:
    """Inject settings and client into the server module."""
    stamina.set_testing(True)
    srv._settings = settings
    srv._client = SearXNGClient(settings)


def _teardown() -> None:
    """Reset server module state."""
    srv._settings = None
    srv._client = None


# ---------------------------------------------------------------------------
# SEARCH-01: time_range="week" accepted
# ---------------------------------------------------------------------------


@respx.mock
async def test_time_range_week_accepted():
    """time_range='week' passes through to upstream as a query param."""
    route = respx.get(f"{_BASE}/search").mock(
        return_value=httpx.Response(200, json=_EMPTY_RESPONSE)
    )
    settings = Settings(**_SETTINGS_KWARGS)
    _setup(settings)
    try:
        result = await srv.search(query="test", time_range="week")
        assert route.called
        request = route.calls.last.request
        assert "time_range=week" in str(request.url)
        assert result == _EMPTY_RESPONSE
    finally:
        _teardown()


# ---------------------------------------------------------------------------
# SEARCH-02: timeout_limit passed to upstream
# ---------------------------------------------------------------------------


@respx.mock
async def test_timeout_limit_passed_to_upstream():
    """timeout_limit=5.0 is forwarded as a query parameter to upstream."""
    route = respx.get(f"{_BASE}/search").mock(
        return_value=httpx.Response(200, json=_EMPTY_RESPONSE)
    )
    settings = Settings(**_SETTINGS_KWARGS)
    _setup(settings)
    try:
        result = await srv.search(query="test", timeout_limit=5.0)
        assert route.called
        request = route.calls.last.request
        assert "timeout_limit=5.0" in str(request.url)
        assert result == _EMPTY_RESPONSE
    finally:
        _teardown()


# ---------------------------------------------------------------------------
# SEC-07: Query length validation
# ---------------------------------------------------------------------------


@respx.mock
async def test_query_exceeding_default_max_length_rejected():
    """Query longer than default max (2048) raises ValueError."""
    respx.get(f"{_BASE}/search").mock(return_value=httpx.Response(200, json=_EMPTY_RESPONSE))
    settings = Settings(**_SETTINGS_KWARGS)
    _setup(settings)
    try:
        with pytest.raises(ValueError, match="maximum allowed length"):
            await srv.search(query="a" * 2049)
    finally:
        _teardown()


@respx.mock
async def test_query_at_exact_max_length_accepted():
    """Query at exactly the default max (2048) is accepted."""
    route = respx.get(f"{_BASE}/search").mock(
        return_value=httpx.Response(200, json=_EMPTY_RESPONSE)
    )
    settings = Settings(**_SETTINGS_KWARGS)
    _setup(settings)
    try:
        await srv.search(query="a" * 2048)
        assert route.called
    finally:
        _teardown()


@respx.mock
async def test_custom_query_max_length_rejects():
    """Custom query_max_length=10 rejects query of length 11."""
    respx.get(f"{_BASE}/search").mock(return_value=httpx.Response(200, json=_EMPTY_RESPONSE))
    settings = Settings(**{**_SETTINGS_KWARGS, "query_max_length": 10})
    _setup(settings)
    try:
        with pytest.raises(ValueError, match="maximum allowed length"):
            await srv.search(query="a" * 11)
    finally:
        _teardown()


@respx.mock
async def test_custom_query_max_length_accepts():
    """Custom query_max_length=10 accepts query of length 10."""
    route = respx.get(f"{_BASE}/search").mock(
        return_value=httpx.Response(200, json=_EMPTY_RESPONSE)
    )
    settings = Settings(**{**_SETTINGS_KWARGS, "query_max_length": 10})
    _setup(settings)
    try:
        await srv.search(query="a" * 10)
        assert route.called
    finally:
        _teardown()


# ---------------------------------------------------------------------------
# SEC-09: Language validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lang", ["en", "en-US", "auto", "zh-Hans"])
@respx.mock
async def test_language_valid_codes_accepted(lang: str):
    """Valid language codes are accepted and passed to upstream."""
    route = respx.get(f"{_BASE}/search").mock(
        return_value=httpx.Response(200, json=_EMPTY_RESPONSE)
    )
    settings = Settings(**_SETTINGS_KWARGS)
    _setup(settings)
    try:
        await srv.search(query="test", language=lang)
        assert route.called
    finally:
        _teardown()


@pytest.mark.parametrize(
    "lang",
    [
        "../../etc",
        "e",
        "en 1; DROP TABLE",
        "123",
        "",
    ],
)
async def test_language_invalid_codes_rejected(lang: str):
    """Invalid language codes raise ValueError before any upstream call."""
    settings = Settings(**_SETTINGS_KWARGS)
    _setup(settings)
    try:
        with pytest.raises(ValueError, match="Invalid language"):
            await srv.search(query="test", language=lang)
    finally:
        _teardown()
