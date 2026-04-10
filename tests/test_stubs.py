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


@pytest.mark.skip(reason="lifespan not wired until Phase 2 (REL-04)")
def test_aclose_fires_on_shutdown():
    """TEST-09: SearXNGClient.aclose() lifespan hook fires on shutdown.

    Contract:
    - When the ASGI app shuts down (lifespan shutdown event), SearXNGClient.aclose()
      is called, which closes the underlying httpx.AsyncClient
    - Verified by monkeypatching aclose() and asserting it was called during
      a lifespan shutdown sequence
    - Guards against SDK bug #1300 regression on version upgrades

    Depends on: REL-04 (Phase 2)
    Unskip when: Phase 2 wires the lifespan handler
    """
