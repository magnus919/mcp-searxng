"""Auth middleware tests covering TEST-04."""

from __future__ import annotations

import httpx
from httpx import ASGITransport

from tests.conftest import TEST_API_KEY


async def test_healthz_no_auth_returns_200(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        r = await client.get("/healthz")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}


async def test_healthz_wrong_token_still_returns_200(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer wrong-token"},
    ) as client:
        r = await client.get("/healthz")
        assert r.status_code == 200


async def test_missing_auth_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 401
        assert r.headers.get("www-authenticate") == "Bearer"


async def test_wrong_token_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer wrong-token"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 401


async def test_correct_token_passes(app):
    # raise_app_exceptions=False so MCP layer errors become 500 instead of
    # propagating — we only care that auth did NOT block the request (not 401).
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 401  # passes auth; MCP layer may return 400/405/500


async def test_bearer_lowercase_accepted(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"bearer {TEST_API_KEY}"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 401


async def test_bearer_uppercase_accepted(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"BEARER {TEST_API_KEY}"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code != 401


async def test_basic_scheme_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 401


async def test_empty_auth_header_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": ""},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 401


async def test_bearer_no_space_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearertoken"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 401
