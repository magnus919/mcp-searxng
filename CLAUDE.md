# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

`mcp-searxng` is an MCP (Model Context Protocol) server that exposes a [SearXNG](https://docs.searxng.org/) instance to MCP-compatible clients. It speaks Streamable HTTP (the current MCP remote-transport standard, which superseded SSE in the 2025-03-26 spec) and enforces bearer-token authentication. The canonical deployment is Docker Compose.

Two tools are registered:

- **`search`** — typed wrapper around SearXNG `/search` (`query`, `categories`, `engines`, `language`, `pageno`, `time_range`, `safesearch`). Forces `format=json` upstream and returns the parsed response (`results`, `infoboxes`, `answers`, `suggestions`, `corrections`, `unresponsive_engines`, `number_of_results`).
- **`list_engines`** — wraps SearXNG `/config` so a consuming LLM can discover which engines and categories an instance supports before calling `search`.

## Commands

### Docker (canonical deployment)

```bash
# Bring up (reads .env in this directory for both container env and port mapping)
docker compose up -d --build

# Tail logs
docker compose logs -f mcp-searxng

# Rebuild after code changes
docker compose up -d --build

# Health check (bypasses auth middleware)
curl http://localhost:${MCP_PORT}/healthz
```

### Local development (without Docker)

```bash
uv sync                        # Create venv, install deps from pyproject.toml
uv run python -m mcp_searxng   # Run server, reading .env from cwd
```

Requires Python 3.12+ and [uv](https://github.com/astral-sh/uv). A populated `.env` must exist in the working directory.

### Lint / format

```bash
uv run ruff check .
uv run ruff format .
```

There is no automated test suite yet.

## Architecture

Four-file package, intentionally thin:

- **`src/mcp_searxng/config.py`** — `Settings` (pydantic-settings). Loads env vars and `.env`. `SEARXNG_BASE_URL` and `MCP_API_KEY` are required fields; the server refuses to start without them.
- **`src/mcp_searxng/searxng_client.py`** — `SearXNGClient`, an `httpx.AsyncClient` wrapper exposing `search(**params)` and `config()`. Handles optional upstream basic auth, pins `format=json`, and joins list params (`categories`, `engines`) into comma-separated strings as the SearXNG API expects.
- **`src/mcp_searxng/server.py`** — Module-level `FastMCP` instance, `@mcp.tool()` registrations for `search` and `list_engines`, a `BearerAuthMiddleware` (Starlette) that short-circuits `/healthz` and rejects anything without `Authorization: Bearer <MCP_API_KEY>` using `secrets.compare_digest` for timing-safe comparison, and `build_app()` which returns the ASGI app from `mcp.streamable_http_app()` with the middleware attached.
- **`src/mcp_searxng/__main__.py`** — Uvicorn entry point. Reuses the settings from `server` and binds to `MCP_HOST:MCP_PORT`.

Tool registration happens at module import time because `@mcp.tool()` decorates at module scope — importing `.server` is what populates the FastMCP instance.

## Configuration

Every runtime knob is an environment variable (see `.env.example` for the full list). Docker Compose reads `.env` in the same directory **both** for container environment (`env_file: .env`) and for port mapping (`${MCP_PORT}:${MCP_PORT}`) — there is no hardcoded port anywhere in `docker-compose.yml` or the Python code. If you change `MCP_PORT` in `.env`, the next `docker compose up` picks it up without edits elsewhere.

`MCP_API_KEY` is a shared secret between the server and clients. Clients must send `Authorization: Bearer <key>` on every request. `/healthz` is the only unauthenticated path.

## MCP SDK conventions used here

- Uses the official `mcp` Python SDK with `FastMCP` (high-level decorator API).
- Tools are `async` functions; **docstrings become the tool description** clients see, so keep them actionable and written for an LLM consumer.
- Type hints drive the tool's input schema — prefer `Literal[...]` and `list[Literal[...]]` over free-form strings so clients get validation and better autocomplete.
- `mcp.streamable_http_app()` returns the ASGI app for Streamable HTTP; middleware is attached via `app.add_middleware(...)` before uvicorn runs it.

## .gitignore intent

The repo commits shared Claude Code configuration (`.claude/settings.json`, `.claude/commands/`, `.claude/agents/`, `.claude/hooks/`, and project-root `CLAUDE.md`) so contributors get the same assistant setup. Personal state is ignored: `.claude/settings.local.json`, `.claude/.credentials.json`, and `.env`. Conversation transcripts and persistent memory live under `~/.claude/` outside the project, so no gitignore rule is needed for them.

<!-- GSD:project-start source:PROJECT.md -->
## Project

**mcp-searxng**

An MCP (Model Context Protocol) server that exposes a SearXNG instance to AI agents over Streamable HTTP (and stdio), gated by bearer-token authentication and deployed as a Docker container. It is both the author's personal search tool for their own AI agent and an open-source project intended for public release so other operators can stand up the same capability without writing code.

**Core Value:** An AI agent gets safe, complete access to a SearXNG instance through MCP, and a Docker/Linux operator can stand the whole thing up with `docker compose up` — no Python experience required.

### Constraints

- **Tech stack**: Python 3.12+, `uv`, `mcp[cli]>=1.2.0` (FastMCP), Starlette, httpx, pydantic-settings, uvicorn — no framework swaps; stick with what's already here
- **License**: Apache 2.0 — already committed in `LICENSE.md`
- **CI/CD**: GitHub Actions free tier — effectively unlimited minutes for public repos; must not require paid runners or self-hosted infra
- **Distribution**: GHCR only — `ghcr.io/magnus919/mcp-searxng`; multi-arch `linux/amd64` + `linux/arm64`; semver via git tags (`vX.Y.Z` → `X.Y.Z`, `X.Y`, `latest`)
- **Deployment model**: Docker Compose canonical; a bundled `docker-compose.yml` must work zero-config for new users
- **Transports**: Streamable HTTP is primary (containerized use case); stdio is a secondary opt-in entry point sharing the same tool registrations
- **Auth**: Bearer token only, `secrets.compare_digest` comparison, `SecretStr` handling of `MCP_API_KEY`
- **Testing**: pytest + pytest-asyncio + respx; use httpx ASGI transport for in-process auth middleware tests; no live upstream dependency in CI
- **Security posture**: non-root container user (already in place); never log token material; never log full query at `INFO`
<!-- GSD:project-end -->

<!-- GSD:stack-start source:codebase/STACK.md -->
## Technology Stack

## Languages
- Python 3.12+ - Entire codebase (required minimum version, enforced in `pyproject.toml`)
## Runtime
- Python 3.12 - Base Docker image `python:3.12-slim`
- `uv` (Astral) - Fast, deterministic package manager and virtual environment manager
- `uv` - Primary package manager for development and containerized builds
- Lockfile: Generated by `uv` when running `uv sync` (recommended but not mandatory)
## Frameworks
- `mcp[cli]` >=1.2.0 - Official Model Context Protocol SDK with `FastMCP` high-level decorator API
- `starlette` >=0.37 - ASGI web framework (used via MCP for middleware and HTTP primitives)
- `httpx` >=0.27 - Async HTTP client library
- `pydantic` >=2.7 - Data validation using Python type hints
- `pydantic-settings` >=2.3 - Settings management from environment variables and `.env` files
- `uvicorn` >=0.30 - ASGI server (production and development)
- `ruff` >=0.6 - Fast Python linter and formatter
## Key Dependencies
- `mcp[cli]` - Enables tool registration and Streamable HTTP transport for MCP clients
- `httpx` - Handles all communication with upstream SearXNG instance (synchronous operations via async wrapper)
- `pydantic-settings` - Loads configuration from `.env` and environment variables; application startup will fail if required fields are missing
- `starlette` - Middleware support for bearer-token authentication
- `uvicorn` - Production-grade ASGI server with configurable host/port/log-level
## Configuration
- `.env` file (required for local development and Docker Compose)
- All configuration loaded via `src/mcp_searxng/config.py` using `pydantic-settings`
- Environment variable naming: snake_case, case-insensitive (pydantic default)
- `SEARXNG_BASE_URL` - Base URL of upstream SearXNG instance (e.g., `https://searx.example.com`)
- `MCP_API_KEY` - Bearer token shared secret for client authentication; recommended length: 32+ hex characters (e.g., `openssl rand -hex 32`)
- `SEARXNG_USERNAME` - HTTP basic auth username for upstream SearXNG (only needed if upstream requires auth)
- `SEARXNG_PASSWORD` - HTTP basic auth password for upstream SearXNG (only needed if upstream requires auth)
- `SEARXNG_USER_AGENT` - Custom User-Agent header for upstream requests (default: `mcp-searxng/0.1`)
- `SEARXNG_TIMEOUT` - Upstream HTTP timeout in seconds (default: `30.0`)
- `MCP_HOST` - Bind address for MCP server (default: `0.0.0.0`; set to `0.0.0.0` in Docker)
- `MCP_PORT` - Bind port for MCP server (default: `8000`; also drives Docker port mapping via `docker-compose.yml`)
- `LOG_LEVEL` - Python logging level (default: `INFO`; values: DEBUG, INFO, WARNING, ERROR)
- `pyproject.toml` - PEP 508 project metadata, dependency declarations, and tool configuration
- Dockerfile uses `hatchling` as build backend (implicit in `uv pip install`)
- Docker image: `python:3.12-slim` with `uv` installed for deterministic dependency resolution
## Platform Requirements
- Python 3.12+ (enforced by `pyproject.toml` `requires-python = ">=3.12"`)
- `uv` package manager (installed globally or via `pip`)
- `.env` file in working directory (copy from `.env.example`)
- No hardcoded paths or platform assumptions in source code
- Docker (canonical deployment via `docker-compose.yml`)
- Docker Compose (orchestrates single service: `mcp-searxng`)
- Accessible upstream SearXNG instance at URL specified in `SEARXNG_BASE_URL`
- Upstream SearXNG must have JSON output enabled in its `settings.yml`:
- Non-root user `mcp` (UID 1001) runs the application for security
- Container runs `python -m mcp_searxng` as the CMD
- No hardcoded port exposure; port driven by `MCP_PORT` env var in `.env`
- Health check: `python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"MCP_PORT\"]}/healthz').read()"`
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->
## Conventions

## Language & Runtime
- **Python 3.12+** — enforced by `pyproject.toml` `requires-python = ">=3.12"`.
- **`from __future__ import annotations`** at the top of every `.py` file. Enables forward-reference-friendly type hints without string-quoting.
- **Async-first** for any I/O. All tool functions and all client methods are `async`.
- **No sync HTTP library.** `httpx.AsyncClient` is used exclusively (`src/mcp_searxng/searxng_client.py:29`). Do not introduce `requests` or sync `urllib` for new code.
## Dependency & Build Tooling
- **`uv`** is the sanctioned package manager:
- **`hatchling`** is the build backend (`pyproject.toml` `[build-system]`). Wheels package `src/mcp_searxng`.
- **`ruff`** handles lint and format. One tool, no Black/isort/flake8 stack:
- **Ruff config** (`pyproject.toml`):
## Configuration Pattern
- **Required fields** use `Field(...)` with no default. Startup fails loudly if they are missing.
- **Optional fields** use `Field(default=...)`. Defaults live in `config.py`, not scattered across call sites.
- **Secrets use `SecretStr`** (`mcp_api_key`, `searxng_password`). Call `.get_secret_value()` only at the point of use, never stored in a plain string field.
- **Every field has a `description=`.** The description doubles as documentation in `.env.example` and in tooling.
- **Grouped by domain** with `# --- Section ---` comment banners inside the class body (`Upstream SearXNG`, `MCP server`, `Logging`).
## MCP Tool Registration Conventions
## HTTP Client Pattern
- **Single long-lived `httpx.AsyncClient`** stored on the wrapper instance (`self._client`). Constructed once in `__init__`, reused across requests. Do not create per-call clients.
- **Base URL is `rstrip("/")`-normalized** before being passed to `httpx.AsyncClient(base_url=...)`.
- **Headers, auth, timeout, and redirects** are all set on the client, not per-request.
- **`response.raise_for_status()`** is called on every response. Upstream 4xx/5xx becomes an `httpx.HTTPStatusError` that propagates up to FastMCP, which surfaces it as a tool error to the client.
- **Params are cleaned before dispatch** — `None` values dropped, lists joined with commas, `format` pinned to `json`. SearXNG expects comma-separated list params; `httpx` would otherwise send repeated keys.
- **`aclose()` method exists but is not called anywhere yet.** The process exit cleans up the client. Flag if you add lifecycle management (lifespan handlers, graceful shutdown).
## Middleware Pattern
- **Subclass `starlette.middleware.base.BaseHTTPMiddleware`.** Implement `async def dispatch(self, request, call_next)`.
- **Middleware constructors take configuration as explicit kwargs** (`api_key=...`), not via globals. This keeps `BearerAuthMiddleware` testable in isolation.
- **Build the `Bearer <key>` string once in `__init__`** (`self._expected = f"Bearer {api_key}"`) so `dispatch` only does a comparison.
- **Timing-safe comparison** via `secrets.compare_digest`. Never use `==` for credential comparison.
- **Unauthenticated paths are short-circuited explicitly** (`if request.url.path == "/healthz": return JSONResponse(...)`). The allowlist is intentionally tiny — any new bypass should be questioned.
- **Middleware is attached in `build_app()`**, not at module import. `mcp.streamable_http_app()` is called, then `app.add_middleware(...)` is called before the app is handed to uvicorn. The order matters: middleware added later wraps middleware added earlier.
## Error Handling Posture
- **Startup errors fail loud.** Missing required `Settings` fields raise `pydantic.ValidationError` at module import, killing the process before uvicorn binds the port.
- **Upstream HTTP errors** bubble up from `response.raise_for_status()` as `httpx.HTTPStatusError`. FastMCP turns these into tool errors returned to the MCP client.
- **Auth failures** return a Starlette `JSONResponse` with `status_code=401` and a `WWW-Authenticate: Bearer` header — never raise.
- **No try/except wrapping** around the `httpx` calls in `searxng_client.py`. Errors are not silenced or reformatted. This is intentional minimalism; if richer error envelopes are needed, add them at the tool layer, not the client layer.
- **No retry logic.** A single upstream failure surfaces immediately to the client.
## Module Layout Per File
## File-Size Posture
## Logging
- **Single named logger** per module: `logger = logging.getLogger("mcp_searxng")` in `server.py`.
- **Configured once in `__main__.py`** via `logging.basicConfig(...)` using `settings.log_level`. No other module calls `basicConfig`.
- **Format string** is hardcoded in `__main__.py`: `"%(asctime)s %(levelname)s %(name)s %(message)s"`. No JSON logging yet.
## What to NOT Do
- **Don't** add a sync `requests` call anywhere.
- **Don't** read env vars outside `config.py`.
- **Don't** compare credentials with `==`.
- **Don't** register tools from a file that isn't imported during normal server startup (tool registration is an import-time side effect).
- **Don't** call `mcp.streamable_http_app()` outside of `build_app()` — it should only be called once per process.
- **Don't** log secrets or full auth headers.
- **Don't** add subdirectories inside `src/mcp_searxng/` unless there are multiple cohesive files that belong together.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->
## Architecture

## Pattern Overview
- MCP server via Streamable HTTP (post-SSE 2025-03-26 spec) over ASGI
- Bearer-token authentication with timing-safe comparison (secrets.compare_digest)
- Single FastMCP instance shared across the process, instantiated at module import time
- Async-first (all I/O is async via httpx.AsyncClient and uvicorn)
- Configuration via environment variables (pydantic-settings) with no hardcoded values
- Health check endpoint (`/healthz`) that bypasses authentication for orchestrator probes
## Layers
- Purpose: Load and validate runtime settings from environment variables and .env files
- Location: `src/mcp_searxng/config.py`
- Contains: `Settings` class (pydantic-settings BaseSettings) with typed fields for SearXNG credentials/URL, MCP host/port, API key, and logging
- Depends on: Nothing (pydantic-settings only)
- Used by: `server.py` (instantiated at module scope) and `__main__.py` (passed to uvicorn)
- Purpose: Provide typed async HTTP wrapper around SearXNG `/search` and `/config` endpoints
- Location: `src/mcp_searxng/searxng_client.py`
- Contains: `SearXNGClient` class wrapping httpx.AsyncClient, with `search(**params)` and `config()` methods that handle parameter normalization (list-to-comma-separated, None-dropping), pinning `format=json`, and optional upstream basic auth
- Depends on: `settings` (config.py)
- Used by: `server.py` tool functions (search, list_engines)
- Purpose: Expose SearXNG functionality as typed MCP tools with LLM-friendly docstrings
- Location: `src/mcp_searxng/server.py`
- Contains: `@mcp.tool()` decorated async functions (`search`, `list_engines`), module-level FastMCP instance instantiation, Literal types for Categories and filter enums
- Depends on: `settings` (config.py) and `client` (searxng_client.py)
- Used by: Streamable HTTP transport layer via mcp.streamable_http_app()
- Purpose: Handle HTTP request/response cycle, apply bearer-token authentication, expose health check
- Location: `src/mcp_searxng/server.py` (BearerAuthMiddleware, build_app function)
- Contains: Starlette BaseHTTPMiddleware that validates Authorization header on every request except `/healthz`, Streamable HTTP ASGI app builder
- Depends on: `settings` (for api_key), `mcp` (FastMCP instance)
- Used by: `__main__.py` entry point
- Purpose: Bootstrap the server, configure logging, bind to host:port
- Location: `src/mcp_searxng/__main__.py`
- Contains: `main()` function that configures Python logging, constructs the ASGI app, and runs uvicorn
- Depends on: `settings` and `build_app()` from server.py
- Used by: Docker CMD or `python -m mcp_searxng`
## Data Flow
- No mutable shared state except the single httpx.AsyncClient instance inside SearXNGClient (shared across all requests, thread-safe by httpx design)
- Settings are immutable (pydantic-settings reads once at startup)
- FastMCP instance is module-scoped singleton (created once at server.py import time)
- Each request creates a new JSON-RPC request context but reuses the same client, settings, and mcp instances
## Key Abstractions
- Purpose: Centralized typed configuration; validation at startup
- Examples: `src/mcp_searxng/config.py` (Settings class)
- Pattern: pydantic BaseSettings with env_file=".env", case_insensitive, SecretStr for sensitive fields (MCP_API_KEY, SEARXNG_PASSWORD), Field with descriptions for documentation
- Purpose: Thin async HTTP client abstracting away SearXNG API quirks (list parameter joining, format pinning, basic auth handling)
- Examples: `src/mcp_searxng/searxng_client.py`
- Pattern: Constructor takes Settings, builds httpx.AsyncClient with base_url/auth/timeout from settings, two public methods (search, config) that abstract away param normalization
- Purpose: Declarative tool registration; docstrings become LLM-visible descriptions, type hints drive input schema
- Examples: `src/mcp_searxng/server.py` (search, list_engines functions with @mcp.tool() decorator)
- Pattern: Async functions at module scope, decorated with @mcp.tool(), Literal types for enums (Category, time_range, safesearch), comprehensive docstrings with Args/Returns blocks
- Purpose: Request-level authentication with timing-safe token comparison; health check bypass
- Examples: `src/mcp_searxng/server.py` (BearerAuthMiddleware class)
- Pattern: Starlette BaseHTTPMiddleware, dispatch method checks path and Authorization header, uses secrets.compare_digest for constant-time comparison
## Entry Points
- Location: `src/mcp_searxng/__main__.py`
- Triggers: Manual invocation or Docker CMD
- Responsibilities: Configure logging, import settings and build_app, start uvicorn on settings.mcp_host:settings.mcp_port
- Location: `Dockerfile` line 27: `CMD ["python", "-m", "mcp_searxng"]`
- Triggers: docker compose up or docker run
- Responsibilities: Same as above, but environment comes from .env file (via docker-compose.yml env_file: .env)
- Location: BearerAuthMiddleware in `src/mcp_searxng/server.py`
- Path: `/healthz`
- Triggers: Docker healthcheck (docker-compose.yml), orchestrator liveness probes
- Responsibilities: Return `{"status": "ok"}` with 200 status, no authentication required
## Error Handling
- Settings validation: pydantic raises ValidationError at startup if SEARXNG_BASE_URL or MCP_API_KEY are missing; server refuses to start
- Missing parameters: FastMCP validates input schema (from type hints) before tool invocation; returns JSON-RPC parse error if missing/wrong type
- Upstream SearXNG errors: SearXNGClient.search/config call raise_for_status(), allowing non-200 to propagate as uvicorn 500 errors
- Auth failures: BearerAuthMiddleware returns 401 with JSON error body and WWW-Authenticate header
- Path not found: FastMCP/ASGI layer returns 404 (no custom handler)
## Cross-Cutting Concerns
- Configured in `src/mcp_searxng/__main__.py` via logging.basicConfig with format "%(asctime)s %(levelname)s %(name)s %(message)s"
- Tool functions in `src/mcp_searxng/server.py` log via logger.info (e.g., search query parameters)
- Level set from settings.log_level (default "INFO")
- Input validation: FastMCP enforces type hints on tool arguments (Literal enums prevent invalid values, list vs single value is type-checked)
- Configuration validation: pydantic-settings validates Settings on instantiation; required fields (SEARXNG_BASE_URL, MCP_API_KEY) cause startup failure if missing
- Upstream validation: SearXNG /search and /config responses are parsed as JSON but no strict schema validation (returned as-is)
- Mechanism: Bearer token via Authorization header, validated on every request (except /healthz) using secrets.compare_digest for timing-safe comparison
- Token source: Environment variable MCP_API_KEY (SecretStr type in pydantic, never logged)
- Failure response: 401 Unauthorized with WWW-Authenticate: Bearer header
- Health check exception: /healthz endpoint bypasses authentication to allow orchestrator probes without holding the secret
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->
## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, or `.github/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->
## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->
## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
