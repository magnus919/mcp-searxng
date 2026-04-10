"""Rate limiting middleware tests covering SEC-05."""

from __future__ import annotations

import httpx
from httpx import ASGITransport

from tests.conftest import TEST_API_KEY


async def test_requests_within_limit_succeed(make_app):
    """Requests within RATE_LIMIT_PER_MINUTE should all get through."""
    app = make_app(rate_limit_per_minute=5)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        for _ in range(5):
            r = await client.post("/mcp")
            assert r.status_code != 429, "Got 429 within limit"


async def test_exceeding_limit_returns_429(make_app):
    """Exceeding RATE_LIMIT_PER_MINUTE should return 429."""
    app = make_app(rate_limit_per_minute=3)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        # Use up tokens
        for _ in range(3):
            await client.post("/mcp")
        # Next request should be rate limited
        r = await client.post("/mcp")
        assert r.status_code == 429
        assert r.json() == {"error": "rate_limit_exceeded"}
        assert r.headers.get("retry-after") == "60"


async def test_healthz_exempt_from_rate_limit(make_app):
    """SEC-05: /healthz is never rate-limited."""
    app = make_app(rate_limit_per_minute=1)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        # Exhaust the limit on a normal path (no auth needed to consume a token)
        await client.post("/mcp")
        # /healthz should still work (exempt)
        for _ in range(5):
            r = await client.get("/healthz")
            assert r.status_code == 200


async def test_readyz_exempt_from_rate_limit(make_app):
    """SEC-05: /readyz is never rate-limited."""
    app = make_app(rate_limit_per_minute=1)
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        # Exhaust the limit on a normal path
        await client.post("/mcp")
        # /readyz should still work (exempt from rate limit; will get 200 or 503 from probe)
        r = await client.get("/readyz")
        assert r.status_code != 429
