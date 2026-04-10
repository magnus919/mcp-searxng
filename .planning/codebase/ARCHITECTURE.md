# Architecture

**Analysis Date:** 2026-04-09

## Pattern Overview

**Overall:** Single-process ASGI web server (FastMCP + Starlette middleware) wrapping an async HTTP client to a remote SearXNG instance. Thin four-layer architecture optimized for simplicity and security.

**Key Characteristics:**
- MCP server via Streamable HTTP (post-SSE 2025-03-26 spec) over ASGI
- Bearer-token authentication with timing-safe comparison (secrets.compare_digest)
- Single FastMCP instance shared across the process, instantiated at module import time
- Async-first (all I/O is async via httpx.AsyncClient and uvicorn)
- Configuration via environment variables (pydantic-settings) with no hardcoded values
- Health check endpoint (`/healthz`) that bypasses authentication for orchestrator probes

## Layers

**Configuration Layer:**
- Purpose: Load and validate runtime settings from environment variables and .env files
- Location: `src/mcp_searxng/config.py`
- Contains: `Settings` class (pydantic-settings BaseSettings) with typed fields for SearXNG credentials/URL, MCP host/port, API key, and logging
- Depends on: Nothing (pydantic-settings only)
- Used by: `server.py` (instantiated at module scope) and `__main__.py` (passed to uvicorn)

**Client Layer:**
- Purpose: Provide typed async HTTP wrapper around SearXNG `/search` and `/config` endpoints
- Location: `src/mcp_searxng/searxng_client.py`
- Contains: `SearXNGClient` class wrapping httpx.AsyncClient, with `search(**params)` and `config()` methods that handle parameter normalization (list-to-comma-separated, None-dropping), pinning `format=json`, and optional upstream basic auth
- Depends on: `settings` (config.py)
- Used by: `server.py` tool functions (search, list_engines)

**Tool/MCP Layer:**
- Purpose: Expose SearXNG functionality as typed MCP tools with LLM-friendly docstrings
- Location: `src/mcp_searxng/server.py`
- Contains: `@mcp.tool()` decorated async functions (`search`, `list_engines`), module-level FastMCP instance instantiation, Literal types for Categories and filter enums
- Depends on: `settings` (config.py) and `client` (searxng_client.py)
- Used by: Streamable HTTP transport layer via mcp.streamable_http_app()

**Transport/Auth Layer:**
- Purpose: Handle HTTP request/response cycle, apply bearer-token authentication, expose health check
- Location: `src/mcp_searxng/server.py` (BearerAuthMiddleware, build_app function)
- Contains: Starlette BaseHTTPMiddleware that validates Authorization header on every request except `/healthz`, Streamable HTTP ASGI app builder
- Depends on: `settings` (for api_key), `mcp` (FastMCP instance)
- Used by: `__main__.py` entry point

**Entry Point Layer:**
- Purpose: Bootstrap the server, configure logging, bind to host:port
- Location: `src/mcp_searxng/__main__.py`
- Contains: `main()` function that configures Python logging, constructs the ASGI app, and runs uvicorn
- Depends on: `settings` and `build_app()` from server.py
- Used by: Docker CMD or `python -m mcp_searxng`

## Data Flow

**Search Request Flow:**

1. MCP client sends HTTP POST with JSON-RPC payload to `/mcp` with `Authorization: Bearer <MCP_API_KEY>` header
2. BearerAuthMiddleware intercepts request
   - If path is `/healthz`, short-circuit and return `{"status": "ok"}` (no auth check)
   - Otherwise, extract Authorization header, use secrets.compare_digest to time-safe compare with expected token
   - If mismatch, return 401 with WWW-Authenticate: Bearer header
3. Request passes through to FastMCP's Streamable HTTP handler, which deserializes JSON-RPC and routes to `search` or `list_engines` tool
4. Tool function (e.g., `search(query="...", categories=...)`) executes:
   - Parameters are normalized by SearXNGClient (lists joined with commas, None values dropped, `format=json` always added)
   - httpx.AsyncClient makes GET request to upstream SearXNG `/search?q=...&format=json&...`
   - Response JSON is parsed and returned to FastMCP handler
5. FastMCP serializes result as JSON-RPC response and sends back to client via Streamable HTTP

**Startup Flow:**

1. `python -m mcp_searxng` or Docker CMD invokes __main__.py
2. main() calls logging.basicConfig with settings.log_level
3. build_app() is called:
   - mcp.streamable_http_app() creates ASGI app from module-level FastMCP instance (with tool registrations already applied at import time)
   - BearerAuthMiddleware wraps the app, bound to settings.mcp_api_key
4. uvicorn.run() starts listening on settings.mcp_host:settings.mcp_port
5. Docker healthcheck begins probing `/healthz` endpoint

**State Management:**
- No mutable shared state except the single httpx.AsyncClient instance inside SearXNGClient (shared across all requests, thread-safe by httpx design)
- Settings are immutable (pydantic-settings reads once at startup)
- FastMCP instance is module-scoped singleton (created once at server.py import time)
- Each request creates a new JSON-RPC request context but reuses the same client, settings, and mcp instances

## Key Abstractions

**Settings (pydantic-settings):**
- Purpose: Centralized typed configuration; validation at startup
- Examples: `src/mcp_searxng/config.py` (Settings class)
- Pattern: pydantic BaseSettings with env_file=".env", case_insensitive, SecretStr for sensitive fields (MCP_API_KEY, SEARXNG_PASSWORD), Field with descriptions for documentation

**SearXNGClient (httpx wrapper):**
- Purpose: Thin async HTTP client abstracting away SearXNG API quirks (list parameter joining, format pinning, basic auth handling)
- Examples: `src/mcp_searxng/searxng_client.py`
- Pattern: Constructor takes Settings, builds httpx.AsyncClient with base_url/auth/timeout from settings, two public methods (search, config) that abstract away param normalization

**FastMCP (@mcp.tool decorators):**
- Purpose: Declarative tool registration; docstrings become LLM-visible descriptions, type hints drive input schema
- Examples: `src/mcp_searxng/server.py` (search, list_engines functions with @mcp.tool() decorator)
- Pattern: Async functions at module scope, decorated with @mcp.tool(), Literal types for enums (Category, time_range, safesearch), comprehensive docstrings with Args/Returns blocks

**BearerAuthMiddleware (Starlette):**
- Purpose: Request-level authentication with timing-safe token comparison; health check bypass
- Examples: `src/mcp_searxng/server.py` (BearerAuthMiddleware class)
- Pattern: Starlette BaseHTTPMiddleware, dispatch method checks path and Authorization header, uses secrets.compare_digest for constant-time comparison

## Entry Points

**`python -m mcp_searxng` (local development):**
- Location: `src/mcp_searxng/__main__.py`
- Triggers: Manual invocation or Docker CMD
- Responsibilities: Configure logging, import settings and build_app, start uvicorn on settings.mcp_host:settings.mcp_port

**Docker CMD:**
- Location: `Dockerfile` line 27: `CMD ["python", "-m", "mcp_searxng"]`
- Triggers: docker compose up or docker run
- Responsibilities: Same as above, but environment comes from .env file (via docker-compose.yml env_file: .env)

**Health Check Endpoint:**
- Location: BearerAuthMiddleware in `src/mcp_searxng/server.py`
- Path: `/healthz`
- Triggers: Docker healthcheck (docker-compose.yml), orchestrator liveness probes
- Responsibilities: Return `{"status": "ok"}` with 200 status, no authentication required

## Error Handling

**Strategy:** Async exceptions propagate to uvicorn/ASGI layer, which returns appropriate HTTP error responses. Network errors from upstream SearXNG are not caught; httpx.raise_for_status() in SearXNGClient.search/config() will raise, causing 500 response.

**Patterns:**
- Settings validation: pydantic raises ValidationError at startup if SEARXNG_BASE_URL or MCP_API_KEY are missing; server refuses to start
- Missing parameters: FastMCP validates input schema (from type hints) before tool invocation; returns JSON-RPC parse error if missing/wrong type
- Upstream SearXNG errors: SearXNGClient.search/config call raise_for_status(), allowing non-200 to propagate as uvicorn 500 errors
- Auth failures: BearerAuthMiddleware returns 401 with JSON error body and WWW-Authenticate header
- Path not found: FastMCP/ASGI layer returns 404 (no custom handler)

## Cross-Cutting Concerns

**Logging:** 
- Configured in `src/mcp_searxng/__main__.py` via logging.basicConfig with format "%(asctime)s %(levelname)s %(name)s %(message)s"
- Tool functions in `src/mcp_searxng/server.py` log via logger.info (e.g., search query parameters)
- Level set from settings.log_level (default "INFO")

**Validation:**
- Input validation: FastMCP enforces type hints on tool arguments (Literal enums prevent invalid values, list vs single value is type-checked)
- Configuration validation: pydantic-settings validates Settings on instantiation; required fields (SEARXNG_BASE_URL, MCP_API_KEY) cause startup failure if missing
- Upstream validation: SearXNG /search and /config responses are parsed as JSON but no strict schema validation (returned as-is)

**Authentication:**
- Mechanism: Bearer token via Authorization header, validated on every request (except /healthz) using secrets.compare_digest for timing-safe comparison
- Token source: Environment variable MCP_API_KEY (SecretStr type in pydantic, never logged)
- Failure response: 401 Unauthorized with WWW-Authenticate: Bearer header
- Health check exception: /healthz endpoint bypasses authentication to allow orchestrator probes without holding the secret

---

*Architecture analysis: 2026-04-09*
