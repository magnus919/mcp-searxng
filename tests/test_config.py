"""Config defaults tests covering SEC-04."""

from __future__ import annotations

from mcp_searxng.config import Settings


def test_mcp_host_defaults_to_localhost():
    """SEC-04: MCP_HOST defaults to 127.0.0.1, not 0.0.0.0."""
    s = Settings(
        searxng_base_url="http://test",
        mcp_api_key="test",
        _env_file=None,
    )
    assert s.mcp_host == "127.0.0.1"


def test_mcp_allowed_origins_defaults_to_wildcard():
    """SEC-04: MCP_ALLOWED_ORIGINS defaults to ["*"]."""
    s = Settings(
        searxng_base_url="http://test",
        mcp_api_key="test",
        _env_file=None,
    )
    assert s.mcp_allowed_origins == ["*"]


def test_rate_limit_per_minute_defaults_to_60():
    """SEC-04: RATE_LIMIT_PER_MINUTE defaults to 60."""
    s = Settings(
        searxng_base_url="http://test",
        mcp_api_key="test",
        _env_file=None,
    )
    assert s.rate_limit_per_minute == 60


def test_mcp_forwarded_allow_ips_defaults_to_empty():
    """SEC-04: MCP_FORWARDED_ALLOW_IPS defaults to empty string."""
    s = Settings(
        searxng_base_url="http://test",
        mcp_api_key="test",
        _env_file=None,
    )
    assert s.mcp_forwarded_allow_ips == ""
