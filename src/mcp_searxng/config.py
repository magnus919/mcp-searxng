"""Runtime configuration loaded from environment variables and .env."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings for the MCP server and its upstream SearXNG client."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Upstream SearXNG ----------------------------------------------------
    searxng_base_url: str = Field(
        ...,
        description=("Base URL of the upstream SearXNG instance, e.g. https://searx.example.com"),
    )
    searxng_username: str | None = Field(
        default=None,
        description="Optional HTTP basic-auth username for the upstream SearXNG.",
    )
    searxng_password: SecretStr | None = Field(
        default=None,
        description="Optional HTTP basic-auth password for the upstream SearXNG.",
    )
    searxng_user_agent: str = Field(
        default="mcp-searxng/0.1",
        description="User-Agent header sent on upstream requests.",
    )
    searxng_connect_timeout: float = Field(
        default=5.0,
        description="Timeout in seconds for establishing a connection to upstream SearXNG.",
    )
    searxng_read_timeout: float = Field(
        default=15.0,
        description="Timeout in seconds for reading a response from upstream SearXNG.",
    )
    searxng_write_timeout: float = Field(
        default=5.0,
        description="Timeout in seconds for sending a request to upstream SearXNG.",
    )
    searxng_pool_timeout: float = Field(
        default=5.0,
        description="Timeout in seconds for acquiring a connection from the pool.",
    )
    searxng_max_retries: int = Field(
        default=3,
        description=(
            "Maximum retry attempts for transient upstream errors "
            "(ConnectError, ReadTimeout, 502/503/504). 4xx errors are never retried."
        ),
    )
    searxng_total_budget: float = Field(
        default=30.0,
        description=(
            "Total wall-time budget in seconds for a single tool call, "
            "including all retries. Prevents retry storms from exceeding "
            "the MCP client's own timeout."
        ),
    )

    # --- MCP server ----------------------------------------------------------
    mcp_api_key: SecretStr = Field(
        ...,
        description=(
            "Bearer token that clients must present in the Authorization "
            "header. Generate a long random value."
        ),
    )
    mcp_host: str = Field(
        default="127.0.0.1",
        description=(
            "Bind address for the MCP server. Defaults to localhost; set to 0.0.0.0 in Docker."
        ),
    )
    mcp_port: int = Field(
        default=8000,
        description="Bind port for the MCP server inside the container.",
    )
    mcp_allowed_origins: list[str] = Field(
        default=["*"],
        description=(
            "Allowed Origin header values for MCP spec compliance. "
            "Comma-separated in env var, e.g. 'https://example.com,https://other.com'. "
            "Use '*' to allow all origins (default, suitable for non-browser clients)."
        ),
    )
    rate_limit_per_minute: int = Field(
        default=60,
        description="Maximum requests per minute per client IP. /healthz and /readyz are exempt.",
    )
    mcp_forwarded_allow_ips: str = Field(
        default="",
        description=(
            "Comma-separated trusted proxy IPs for X-Forwarded-For. "
            "When set, uvicorn's ProxyHeadersMiddleware rewrites scope['client'] "
            "with the real client IP. Empty string disables proxy header processing."
        ),
    )
    query_max_length: int = Field(
        default=2048,
        description=(
            "Maximum allowed length for search query strings. "
            "Queries exceeding this limit are rejected before reaching upstream."
        ),
    )

    # --- Logging -------------------------------------------------------------
    log_level: str = Field(
        default="INFO",
        description="Python log level (DEBUG, INFO, WARNING, ERROR).",
    )
    log_format: Literal["json", "text"] = Field(
        default="text",
        description=(
            "Log output format. 'json' for machine-parseable NDJSON, "
            "'text' for human-readable console."
        ),
    )
