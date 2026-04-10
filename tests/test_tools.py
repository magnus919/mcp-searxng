"""Tool guardrail tests covering TEST-07."""

from __future__ import annotations

import inspect

from mcp_searxng.server import search

FORBIDDEN_PARAMS = {"enabled_plugins", "autocomplete", "image_proxy", "theme"}
EXPECTED_PARAMS = {
    "query",
    "categories",
    "engines",
    "language",
    "pageno",
    "time_range",
    "safesearch",
}


def test_search_signature_excludes_forbidden_params():
    """TEST-07: UI-only SearXNG params must NOT appear in the search tool signature.

    These params have zero effect on the JSON response (verified against SearXNG
    source). Exposing them would mislead LLM consumers and expand the test surface
    for no benefit. FastMCP silently strips extra params, so the type signature
    is the only guardrail -- this test enforces it.
    """
    sig = inspect.signature(search)
    param_names = set(sig.parameters.keys())
    for forbidden in FORBIDDEN_PARAMS:
        assert forbidden not in param_names, (
            f"'{forbidden}' must NOT be a parameter of the search tool"
        )


def test_search_signature_includes_expected_params():
    """Positive check: all documented search params are present."""
    sig = inspect.signature(search)
    param_names = set(sig.parameters.keys())
    for expected in EXPECTED_PARAMS:
        assert expected in param_names, f"'{expected}' is missing from the search tool signature"
