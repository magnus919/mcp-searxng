"""SearXNGClient tests covering TEST-05 and TEST-06."""

from __future__ import annotations

import httpx
import pytest
import respx

from mcp_searxng.config import Settings
from mcp_searxng.searxng_client import SearXNGClient


@pytest.fixture
def searxng_settings() -> Settings:
    return Settings(
        searxng_base_url="http://searxng.test",
        mcp_api_key="test-key",
        searxng_max_retries=3,
    )


# --- TEST-05: SearXNGClient.search() ---


@respx.mock
async def test_search_happy_path(searxng_settings):
    respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(
            200, json={"results": [{"title": "Python"}], "number_of_results": 1}
        )
    )
    client = SearXNGClient(searxng_settings)
    result = await client.search(q="python")
    assert result["results"][0]["title"] == "Python"
    assert result["number_of_results"] == 1
    # Verify format=json was sent
    assert "format=json" in str(respx.calls.last.request.url)


@respx.mock
async def test_search_none_params_dropped(searxng_settings):
    respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    client = SearXNGClient(searxng_settings)
    await client.search(q="test", language=None)
    url = str(respx.calls.last.request.url)
    assert "language" not in url
    assert "q=test" in url


@respx.mock
async def test_search_list_params_joined(searxng_settings):
    respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    client = SearXNGClient(searxng_settings)
    await client.search(q="test", categories=["general", "images"])
    url = str(respx.calls.last.request.url)
    assert "categories=general%2Cimages" in url or "categories=general,images" in url


@respx.mock
async def test_search_upstream_503_raises(searxng_settings):
    respx.get("http://searxng.test/search").mock(return_value=httpx.Response(503))
    client = SearXNGClient(searxng_settings)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.search(q="test")
    assert exc_info.value.response.status_code == 503


@respx.mock
async def test_search_upstream_400_raises(searxng_settings):
    respx.get("http://searxng.test/search").mock(return_value=httpx.Response(400))
    client = SearXNGClient(searxng_settings)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.search(q="test")
    assert exc_info.value.response.status_code == 400


# --- TEST-06: SearXNGClient.config() ---


@respx.mock
async def test_config_happy_path(searxng_settings):
    respx.get("http://searxng.test/config").mock(
        return_value=httpx.Response(
            200,
            json={
                "engines": [{"name": "duckduckgo"}],
                "categories": ["general"],
            },
        )
    )
    client = SearXNGClient(searxng_settings)
    result = await client.config()
    assert result["engines"][0]["name"] == "duckduckgo"
    assert "general" in result["categories"]


@respx.mock
async def test_config_upstream_500_raises(searxng_settings):
    respx.get("http://searxng.test/config").mock(return_value=httpx.Response(500))
    client = SearXNGClient(searxng_settings)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.config()
    assert exc_info.value.response.status_code == 500


# --- REL-02: Retry behavior ---


@respx.mock
async def test_retry_2x503_then_success(searxng_settings):
    """2x503 then 200 should succeed after retry."""
    respx.get("http://searxng.test/search").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(503),
            httpx.Response(200, json={"results": []}),
        ]
    )
    client = SearXNGClient(searxng_settings)
    result = await client.search(q="test")
    assert result == {"results": []}
    assert len(respx.calls) == 3


@respx.mock
async def test_retry_3x503_raises(searxng_settings):
    """3x503 should exhaust retries and raise."""
    respx.get("http://searxng.test/search").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(503),
            httpx.Response(503),
        ]
    )
    client = SearXNGClient(searxng_settings)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.search(q="test")
    assert exc_info.value.response.status_code == 503
    assert len(respx.calls) == 3


@respx.mock
async def test_retry_4xx_never_retried(searxng_settings):
    """4xx errors should never be retried."""
    respx.get("http://searxng.test/search").mock(return_value=httpx.Response(422))
    client = SearXNGClient(searxng_settings)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.search(q="test")
    assert exc_info.value.response.status_code == 422
    assert len(respx.calls) == 1  # No retry


@respx.mock
async def test_retry_connect_error(searxng_settings):
    """ConnectError should be retried."""
    respx.get("http://searxng.test/search").mock(
        side_effect=[
            httpx.ConnectError("refused"),
            httpx.ConnectError("refused"),
            httpx.Response(200, json={"results": []}),
        ]
    )
    client = SearXNGClient(searxng_settings)
    result = await client.search(q="test")
    assert result == {"results": []}
    assert len(respx.calls) == 3


# --- SEC-08: follow_redirects ---


@respx.mock
async def test_follow_redirects_disabled(searxng_settings):
    """Redirect responses are not followed (SEC-08)."""
    respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(301, headers={"Location": "http://evil.test/search"})
    )
    client = SearXNGClient(searxng_settings)
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.search(q="test")
    assert exc_info.value.response.status_code == 301
    assert len(respx.calls) == 1  # No redirect followed


# --- REL-01: Granular timeouts ---


def test_granular_timeout_applied(searxng_settings):
    """Constructor applies httpx.Timeout with individual dimensions (REL-01)."""
    client = SearXNGClient(searxng_settings)
    t = client._client.timeout
    assert t.connect == 5.0
    assert t.read == 15.0
    assert t.write == 5.0
    assert t.pool == 5.0


# --- REL-05: probe() ---


@respx.mock
async def test_probe_happy_path(searxng_settings):
    """probe() returns True when upstream /config responds 200."""
    respx.get("http://searxng.test/config").mock(
        return_value=httpx.Response(200, json={"engines": []})
    )
    client = SearXNGClient(searxng_settings)
    result = await client.probe()
    assert result is True


@respx.mock
async def test_probe_upstream_500(searxng_settings):
    """probe() returns False when upstream returns 5xx."""
    respx.get("http://searxng.test/config").mock(
        return_value=httpx.Response(500)
    )
    client = SearXNGClient(searxng_settings)
    result = await client.probe()
    assert result is False


@respx.mock
async def test_probe_connect_error(searxng_settings):
    """probe() returns False when upstream is unreachable."""
    respx.get("http://searxng.test/config").mock(
        side_effect=httpx.ConnectError("refused")
    )
    client = SearXNGClient(searxng_settings)
    result = await client.probe()
    assert result is False
