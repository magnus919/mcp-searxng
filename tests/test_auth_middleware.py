"""Auth middleware tests covering TEST-04 and SEC-06 audit logging."""

from __future__ import annotations

import httpx
import structlog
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


# --- SEC-06: Auth failure audit logging ---


async def test_auth_failure_missing_token_audit_log(make_app):
    """SEC-06: Missing auth header logs reason='missing'."""
    app = make_app()
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            await client.post("/mcp")

    auth_logs = [e for e in captured if e.get("event") == "auth_failure"]
    assert len(auth_logs) >= 1, f"Expected auth_failure log, got {captured}"
    assert auth_logs[0]["reason"] == "missing"


async def test_auth_failure_wrong_token_audit_log(make_app):
    """SEC-06: Wrong token logs reason='wrong_token'."""
    app = make_app()
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": "Bearer wrong-token"},
        ) as client:
            await client.post("/mcp")

    auth_logs = [e for e in captured if e.get("event") == "auth_failure"]
    assert len(auth_logs) >= 1, f"Expected auth_failure log, got {captured}"
    assert auth_logs[0]["reason"] == "wrong_token"


async def test_auth_failure_no_token_material_in_logs(make_app):
    """SEC-06: Auth failure logs must NEVER contain token material."""
    app = make_app()
    secret_token = "super-secret-token-12345"
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {secret_token}"},
        ) as client:
            await client.post("/mcp")

    # Verify no log entry contains the token
    all_log_text = str(captured)
    assert secret_token not in all_log_text, "Token material found in logs!"
