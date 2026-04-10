"""Tests that were originally stubs for future-phase features.

TEST-08 (stdio) was a skip-stub until Phase 5. It is now implemented below.
TEST-09 (aclose) was implemented in Phase 2 and lives here alongside it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest


def test_stdio_stdout_contains_only_jsonrpc():
    """TEST-08: subprocess test for stdio transport stdout cleanliness.

    Starts ``python -m mcp_searxng --stdio`` as a subprocess, sends an
    MCP ``initialize`` request followed by an ``initialized`` notification
    via stdin, then closes stdin to trigger shutdown.

    Asserts:
    - Every non-empty line on stdout is valid JSON with a ``jsonrpc`` key.
    - At least one JSON-RPC response is received (the initialize reply).
    - No log lines, warnings, or tracebacks leak onto stdout.
    """
    env = {
        **os.environ,
        "SEARXNG_BASE_URL": "http://localhost:9999",  # Does not need to be reachable
        "MCP_API_KEY": "test-key-for-stdio",
    }

    # MCP initialize request (JSON-RPC 2.0)
    init_request = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0.1"},
            },
        }
    )

    # MCP initialized notification (no id = notification)
    initialized_notif = json.dumps(
        {
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
        }
    )

    proc = subprocess.Popen(
        [sys.executable, "-m", "mcp_searxng", "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
    )

    # Send initialize, then initialized notification, then close stdin
    stdin_payload = init_request + "\n" + initialized_notif + "\n"
    stdout_data, stderr_data = proc.communicate(input=stdin_payload, timeout=15)

    # Every non-empty line on stdout must be valid JSON-RPC
    stdout_lines = [line for line in stdout_data.splitlines() if line.strip()]
    for i, line in enumerate(stdout_lines):
        try:
            parsed = json.loads(line)
            assert "jsonrpc" in parsed, (
                f"stdout line {i + 1} is JSON but not JSON-RPC: {line[:200]}"
            )
        except json.JSONDecodeError:
            pytest.fail(f"stdout line {i + 1} is not valid JSON: {line[:200]}")

    # Must have received at least the initialize response
    assert len(stdout_lines) >= 1, (
        f"Expected at least 1 JSON-RPC response on stdout, got {len(stdout_lines)}"
    )


async def test_aclose_fires_on_shutdown(test_settings):
    """TEST-09: SearXNGClient.aclose() fires on shutdown.

    Contract:
    - When the ASGI app shuts down (lifespan shutdown event), SearXNGClient.aclose()
      is called, which closes the underlying httpx.AsyncClient
    - Verified by monkeypatching aclose() and asserting it was called during
      a lifespan shutdown sequence
    - Guards against SDK bug #1300 regression on version upgrades

    Depends on: REL-04 (Phase 2)
    """
    import asyncio
    from unittest.mock import AsyncMock

    import mcp_searxng.server as srv

    srv._settings = test_settings
    srv._client = None

    app = srv.build_app()

    # Get the client that _lifespan_cm will close and mock aclose
    client = srv.get_client()
    client.aclose = AsyncMock()

    scope = {"type": "lifespan", "asgi": {"version": "3.0"}}
    startup_done = asyncio.Event()
    shutdown_requested = asyncio.Event()

    call_count = 0

    async def receive():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"type": "lifespan.startup"}
        await shutdown_requested.wait()
        return {"type": "lifespan.shutdown"}

    async def send(msg):
        if msg["type"] == "lifespan.startup.complete":
            startup_done.set()

    task = asyncio.create_task(app(scope, receive, send))

    await asyncio.wait_for(startup_done.wait(), timeout=5.0)
    shutdown_requested.set()
    await asyncio.wait_for(task, timeout=5.0)

    client.aclose.assert_awaited_once()

    srv._settings = None
    srv._client = None
