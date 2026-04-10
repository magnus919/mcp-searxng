"""Skip stubs for tests whose dependencies are in future phases.

These stubs document the behavioral contracts that will be verified
once the underlying features land. They are NOT placeholders — the
test body describes the expected behavior in enough detail that
unskipping them in the target phase is a fill-in-the-blanks exercise.
"""

from __future__ import annotations

import pytest


@pytest.mark.skip(reason="--stdio not implemented until Phase 5 (TRANS-01)")
def test_stdio_stdout_contains_only_jsonrpc():
    """TEST-08: subprocess test for stdio transport stdout cleanliness.

    Contract:
    - `python -m mcp_searxng --stdio` starts successfully
    - stdout contains ONLY well-framed JSON-RPC messages
    - No log lines on stdout (all logging goes to stderr)
    - No Python warnings on stdout
    - No tracebacks on stdout
    - Verified by capturing subprocess stdout and parsing every line as JSON

    Depends on: TRANS-01, TRANS-02 (Phase 5)
    Unskip when: Phase 5 delivers --stdio entry point
    """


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
