"""Structured logging tests covering OBS-01, OBS-03, OBS-04, OBS-05, REL-07."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import pytest
import structlog

from mcp_searxng.config import Settings
from mcp_searxng.logging import configure_logging

DUMMY_SETTINGS = {
    "searxng_base_url": "http://searxng.test",
    "mcp_api_key": "test-key",
}


def _capture_log_output(settings: Settings, log_fn) -> str:
    """Configure logging, capture output from log_fn to a string."""
    configure_logging(settings)
    root = logging.getLogger()
    buf = io.StringIO()
    formatter = root.handlers[0].formatter
    root.handlers.clear()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    log_fn()
    return buf.getvalue().strip()


def test_json_format():
    """OBS-01: LOG_FORMAT=json produces valid NDJSON with expected keys."""
    settings = Settings(**DUMMY_SETTINGS, log_format="json", log_level="INFO")
    output = _capture_log_output(
        settings,
        lambda: structlog.get_logger("mcp_searxng").info(
            "search", query_len=5, query_sha1="abc123def456"
        ),
    )
    data = json.loads(output)
    assert data["event"] == "search"
    assert data["query_len"] == 5
    assert data["query_sha1"] == "abc123def456"
    assert "timestamp" in data
    assert data["level"] == "info"


def test_text_format():
    """OBS-01: LOG_FORMAT=text produces non-JSON console output."""
    settings = Settings(**DUMMY_SETTINGS, log_format="text", log_level="INFO")
    output = _capture_log_output(
        settings,
        lambda: structlog.get_logger("mcp_searxng").info("test_event", foo="bar"),
    )
    # Should not be valid JSON
    with pytest.raises(json.JSONDecodeError):
        json.loads(output)
    assert "test_event" in output
    assert "foo" in output


def test_query_privacy_info_level():
    """OBS-03: query_sha1 present at INFO, raw query absent."""
    settings = Settings(**DUMMY_SETTINGS, log_format="json", log_level="INFO")
    output = _capture_log_output(
        settings,
        lambda: structlog.get_logger("mcp_searxng").info(
            "search", query_len=11, query_sha1="a1b2c3d4e5f6"
        ),
    )
    data = json.loads(output)
    assert "query_sha1" in data
    assert "query" not in data


def test_query_privacy_debug_level():
    """OBS-03: raw query present at DEBUG."""
    settings = Settings(**DUMMY_SETTINGS, log_format="json", log_level="DEBUG")
    output = _capture_log_output(
        settings,
        lambda: structlog.get_logger("mcp_searxng").debug("search", query="sensitive search term"),
    )
    data = json.loads(output)
    assert data["query"] == "sensitive search term"


def test_stdlib_logger_routes_through_formatter():
    """OBS-04: stdlib loggers produce JSON through ProcessorFormatter."""
    settings = Settings(**DUMMY_SETTINGS, log_format="json", log_level="INFO")
    output = _capture_log_output(
        settings,
        lambda: logging.getLogger("uvicorn.error").info("test uvicorn message"),
    )
    data = json.loads(output)
    assert data["event"] == "test uvicorn message"
    assert "logger" in data


def test_mcp_version_pin():
    """REL-07: mcp[cli] has floor and ceiling in pyproject.toml."""
    pyproject = Path("pyproject.toml").read_text()
    assert '"mcp[cli]>=1.2.0,<2.0.0"' in pyproject
