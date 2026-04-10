"""Entry point: `python -m mcp_searxng`."""

from __future__ import annotations

import argparse
import asyncio
import sys
import warnings
from typing import Any

import uvicorn

from .logging import configure_logging
from .server import _lifespan_cm, build_app, get_settings, mcp


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="mcp_searxng",
        description="MCP server exposing SearXNG search.",
    )
    parser.add_argument(
        "--stdio",
        action="store_true",
        help="Run in stdio transport mode (JSON-RPC on stdin/stdout, logs on stderr).",
    )
    return parser.parse_args()


async def _run_stdio() -> None:
    """Run the MCP server in stdio transport mode.

    Wraps mcp.run_stdio_async() inside _lifespan_cm so the SearXNGClient
    is created on startup and closed on shutdown, exactly as in HTTP mode.
    All logging goes to stderr; stdout is reserved for JSON-RPC only.
    """
    async with _lifespan_cm():
        await mcp.run_stdio_async()


def main() -> None:
    args = _parse_args()
    s = get_settings()

    if args.stdio:
        # Route all logging to stderr so stdout stays clean for JSON-RPC (D-07).
        configure_logging(s, stream=sys.stderr)
        # Route Python warnings through logging (which goes to stderr) so
        # they never pollute stdout (D-09).
        warnings.captureWarnings(True)
        asyncio.run(_run_stdio())
    else:
        configure_logging(s)

        run_kwargs: dict[str, Any] = {
            "host": s.mcp_host,
            "port": s.mcp_port,
            "log_level": s.log_level.lower(),
            "log_config": None,
        }

        # Enable proxy header processing only when trusted proxy IPs are configured (SEC-10).
        # This tells uvicorn's ProxyHeadersMiddleware to rewrite scope["client"]
        # from X-Forwarded-For, but ONLY for requests from the specified IPs.
        if s.mcp_forwarded_allow_ips:
            run_kwargs["proxy_headers"] = True
            run_kwargs["forwarded_allow_ips"] = s.mcp_forwarded_allow_ips

        uvicorn.run(build_app(), **run_kwargs)


if __name__ == "__main__":
    main()
