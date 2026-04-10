"""Uvicorn entry point: `python -m mcp_searxng`."""

from __future__ import annotations

import uvicorn

from .logging import configure_logging
from .server import build_app, get_settings


def main() -> None:
    s = get_settings()
    configure_logging(s)
    uvicorn.run(
        build_app(),
        host=s.mcp_host,
        port=s.mcp_port,
        log_level=s.log_level.lower(),
        log_config=None,
    )


if __name__ == "__main__":
    main()
