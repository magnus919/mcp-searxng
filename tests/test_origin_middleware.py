"""Origin validation middleware tests covering SEC-03."""

from __future__ import annotations

import httpx
from httpx import ASGITransport

from tests.conftest import TEST_API_KEY


async def test_no_origin_header_allowed(make_app):
    """No Origin header -> request passes through (non-browser client)."""
    app = make_app(mcp_allowed_origins=["https://example.com"])
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 403


async def test_matching_origin_allowed(make_app):
    """Origin in allowlist -> request passes through."""
    app = make_app(mcp_allowed_origins=["https://example.com"])
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {TEST_API_KEY}",
            "Origin": "https://example.com",
        },
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 403


async def test_mismatching_origin_returns_403(make_app):
    """Origin NOT in allowlist -> 403."""
    app = make_app(mcp_allowed_origins=["https://example.com"])
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {TEST_API_KEY}",
            "Origin": "https://evil.com",
        },
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 403


async def test_wildcard_allows_any_origin(make_app):
    """MCP_ALLOWED_ORIGINS=["*"] -> any origin allowed."""
    app = make_app(mcp_allowed_origins=["*"])
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {TEST_API_KEY}",
            "Origin": "https://anything.com",
        },
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 403


async def test_origin_mismatch_returns_json_error(make_app):
    """403 response body contains JSON error."""
    app = make_app(mcp_allowed_origins=["https://example.com"])
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {TEST_API_KEY}",
            "Origin": "https://evil.com",
        },
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 403
        assert r.json() == {"error": "origin_not_allowed"}


async def test_multiple_allowed_origins(make_app):
    """Multiple origins in allowlist; second one matches."""
    app = make_app(mcp_allowed_origins=["https://a.com", "https://b.com"])
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {TEST_API_KEY}",
            "Origin": "https://b.com",
        },
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 403
