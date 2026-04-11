# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - UNRELEASED

### Added

- MCP server exposing SearXNG `/search` and `/config` as `search` and `list_engines` tools
- Streamable HTTP transport (MCP spec 2025-03-26) with bearer-token authentication
- stdio transport (`--stdio` flag) for pipe-based MCP clients
- Bundled SearXNG in `docker-compose.yml` for zero-config deployment
- Structured logging via structlog with JSON and text output formats
- Pure ASGI middleware stack: request logging, Origin validation, rate limiting, bearer auth
- Per-IP rate limiting with configurable limit (default 60 req/min)
- Origin header validation per MCP spec (configurable allowlist)
- Granular upstream timeouts (connect, read, write, pool) with retry on transient errors
- Total wall-time budget for tool calls to prevent retry storms
- Query length validation (configurable max, default 2048 chars)
- Language parameter validation
- Deep health check (`/readyz`) that probes upstream SearXNG reachability
- Shallow health check (`/healthz`) for orchestrator liveness probes
- Graceful shutdown with SearXNGClient.aclose() via lifespan handler
- Non-root container user (UID 1001)
- Pinned base image digest for reproducible builds
- Dependabot configuration for uv, Docker, and GitHub Actions
- CI pipeline: lint, test, Docker build, compose integration test
- Multi-arch Docker images (linux/amd64, linux/arm64) via native GitHub runners
- 95+ automated tests (pytest + respx + httpx ASGI transport)

[0.1.0]: https://github.com/magnus919/mcp-searxng/releases/tag/v0.1.0
