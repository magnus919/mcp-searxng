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


# --- TEST-05 retry stubs (Phase 3 scope -- REL-02) ---


@pytest.mark.skip(reason="retry logic not implemented until Phase 3 (REL-02)")
async def test_retry_2x503_then_success():
    """2x503 then 200 should succeed after retry."""


@pytest.mark.skip(reason="retry logic not implemented until Phase 3 (REL-02)")
async def test_retry_3x503_raises():
    """3x503 should exhaust retries and raise."""


@pytest.mark.skip(reason="retry logic not implemented until Phase 3 (REL-02)")
async def test_retry_4xx_never_retried():
    """4xx errors should never be retried."""


@pytest.mark.skip(reason="retry logic not implemented until Phase 3 (REL-02)")
async def test_retry_connect_error():
    """ConnectError should be retried."""


@pytest.mark.skip(reason="retry logic not implemented until Phase 3 (REL-02)")
async def test_retry_total_budget_timeout():
    """Total budget exceeded should raise TimeoutError."""


# --- TEST-06 probe() stubs (Phase 4 scope -- REL-05) ---


@pytest.mark.skip(reason="probe() not implemented until Phase 4 (REL-05)")
async def test_probe_happy_path():
    """probe() with reachable upstream should return True/OK."""


@pytest.mark.skip(reason="probe() not implemented until Phase 4 (REL-05)")
async def test_probe_failure():
    """probe() with unreachable upstream should raise or return failure."""
