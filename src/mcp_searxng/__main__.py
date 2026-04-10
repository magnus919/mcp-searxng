"""Uvicorn entry point: `python -m mcp_searxng`."""

from __future__ import annotations

from typing import Any

import uvicorn

from .logging import configure_logging
from .server import build_app, get_settings


def main() -> None:
    s = get_settings()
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
