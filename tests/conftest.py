"""Shared pytest fixtures for mcp-searxng test suite."""

from __future__ import annotations

import httpx
import pytest
import stamina
import structlog
from httpx import ASGITransport

import mcp_searxng.server as srv
from mcp_searxng.config import Settings

TEST_API_KEY = "test-api-key-for-pytest"

TEST_SETTINGS_KWARGS = {
    "searxng_base_url": "http://searxng.test",
    "mcp_api_key": TEST_API_KEY,
}


@pytest.fixture(autouse=True)
def _reset_structlog():
    """Reset structlog between tests to prevent cached-logger leakage."""
    yield
    structlog.reset_defaults()


@pytest.fixture(autouse=True)
def _reset_stamina():
    """Ensure stamina testing mode is reset between tests."""
    yield
    stamina.set_testing(False)


@pytest.fixture
def test_settings() -> Settings:
    """Create a Settings instance with dummy values — no .env needed."""
    return Settings(**TEST_SETTINGS_KWARGS)


@pytest.fixture
def app(test_settings):
    """Build a fresh ASGI app per test with injected settings.

    Resets server module caches before and after each test (D-04).
    """
    srv._settings = test_settings
    srv._client = None
    yield srv.build_app()
    srv._settings = None
    srv._client = None


@pytest.fixture
async def http_client(app):
    """Async httpx client hitting the ASGI app in-process (TEST-02).

    Pre-configured with the test bearer token.
    """
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_API_KEY}"},
    ) as client:
        yield client


@pytest.fixture
def make_app():
    """Factory fixture: build an ASGI app with custom Settings kwargs.

    Usage: app = make_app(mcp_allowed_origins=["https://example.com"], rate_limit_per_minute=5)
    """

    def _make(**overrides):
        kwargs = {**TEST_SETTINGS_KWARGS, **overrides}
        settings = Settings(**kwargs)
        srv._settings = settings
        srv._client = None
        return srv.build_app()

    yield _make
    srv._settings = None
    srv._client = None
