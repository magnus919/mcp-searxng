"""Uvicorn entry point: `python -m mcp_searxng`."""

from __future__ import annotations

import logging

import uvicorn

from .server import build_app, get_settings


def main() -> None:
    s = get_settings()
    logging.basicConfig(
        level=s.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    uvicorn.run(
        build_app(),
        host=s.mcp_host,
        port=s.mcp_port,
        log_level=s.log_level.lower(),
    )


if __name__ == "__main__":
    main()
