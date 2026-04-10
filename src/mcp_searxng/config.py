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
    searxng_timeout: float = Field(
        default=30.0,
        description="Upstream HTTP timeout in seconds.",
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
        default="0.0.0.0",
        description="Bind address for the MCP server inside the container.",
    )
    mcp_port: int = Field(
        default=8000,
        description="Bind port for the MCP server inside the container.",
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
