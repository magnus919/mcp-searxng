"""Readyz deep health check tests covering REL-05 and REL-06."""

from __future__ import annotations

import httpx
import respx
from httpx import ASGITransport

from tests.conftest import TEST_API_KEY


@respx.mock
async def test_readyz_returns_200_when_upstream_ok(make_app):
    """REL-05: GET /readyz with valid token -> 200 when upstream reachable."""
    respx.get("http://searxng.test/config").mock(
        return_value=httpx.Response(200, json={"engines": []})
    )
    app = make_app()
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        r = await client.get("/readyz")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


@respx.mock
async def test_readyz_returns_503_when_upstream_down(make_app):
    """REL-05: GET /readyz -> 503 when upstream unreachable."""
    respx.get("http://searxng.test/config").mock(
        side_effect=httpx.ConnectError("refused")
    )
    app = make_app()
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        r = await client.get("/readyz")
        assert r.status_code == 503
        assert r.json()["status"] == "upstream_unreachable"


@respx.mock
async def test_readyz_returns_503_when_upstream_500(make_app):
    """REL-05: GET /readyz -> 503 when upstream returns error."""
    respx.get("http://searxng.test/config").mock(
        return_value=httpx.Response(500)
    )
    app = make_app()
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        r = await client.get("/readyz")
        assert r.status_code == 503


async def test_readyz_requires_auth(make_app):
    """REL-06: GET /readyz without auth -> 401."""
    app = make_app()
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        r = await client.get("/readyz")
        assert r.status_code == 401
        assert r.headers.get("www-authenticate") == "Bearer"


async def test_readyz_wrong_token_returns_401(make_app):
    """REL-06: GET /readyz with wrong token -> 401."""
    app = make_app()
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer wrong"},
    ) as client:
        r = await client.get("/readyz")
        assert r.status_code == 401
