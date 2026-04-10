"""Request logging middleware tests covering OBS-02."""

from __future__ import annotations

import httpx
import structlog
from httpx import ASGITransport

from tests.conftest import TEST_API_KEY


async def test_request_log_contains_required_fields(make_app):
    """OBS-02: Every request produces log with method, path, client_ip, status, duration_ms."""
    app = make_app()
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            await client.get("/healthz")

    # Find the "request" log entry from RequestLogMiddleware
    request_logs = [e for e in captured if e.get("event") == "request"]
    assert len(request_logs) >= 1, f"No 'request' log found in {captured}"
    entry = request_logs[0]
    assert entry["method"] == "GET"
    assert entry["path"] == "/healthz"
    assert "client_ip" in entry
    assert entry["status"] == 200
    assert "duration_ms" in entry
    assert isinstance(entry["duration_ms"], (int, float))


async def test_request_log_captures_401_status(make_app):
    """OBS-02: Request log captures 401 status for failed auth."""
    app = make_app()
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            await client.post("/mcp")  # no auth -> 401

    request_logs = [e for e in captured if e.get("event") == "request"]
    assert len(request_logs) >= 1, f"No 'request' log found in {captured}"
    entry = request_logs[0]
    assert entry["status"] == 401


async def test_request_log_captures_403_origin_mismatch(make_app):
    """OBS-02: Request log captures 403 for origin mismatch."""
    app = make_app(mcp_allowed_origins=["https://allowed.com"])
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Origin": "https://evil.com"},
        ) as client:
            await client.post("/mcp")  # origin mismatch -> 403

    request_logs = [e for e in captured if e.get("event") == "request"]
    assert len(request_logs) >= 1, f"No 'request' log found in {captured}"
    entry = request_logs[0]
    assert entry["status"] == 403


async def test_request_log_captures_429_rate_limited(make_app):
    """OBS-02: Request log captures 429 for rate-limited requests."""
    app = make_app(rate_limit_per_minute=1)
    with structlog.testing.capture_logs() as captured:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers={"Authorization": f"Bearer {TEST_API_KEY}"},
        ) as client:
            await client.post("/mcp")  # uses the 1 token
            await client.post("/mcp")  # should be rate limited -> 429

    request_logs = [e for e in captured if e.get("event") == "request"]
    statuses = [e["status"] for e in request_logs]
    assert 429 in statuses, f"Expected 429 in statuses, got {statuses}"
