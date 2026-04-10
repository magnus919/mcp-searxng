# External Integrations

**Analysis Date:** 2026-04-09

## APIs & External Services

**Upstream SearXNG Search Engine:**
- SearXNG - Metasearch engine aggregating results from multiple search backends
  - SDK/Client: Custom async wrapper `SearXNGClient` in `src/mcp_searxng/searxng_client.py`
  - Transport: HTTP/HTTPS via `httpx.AsyncClient`
  - Auth: Optional HTTP basic authentication (username + password from `SEARXNG_USERNAME` / `SEARXNG_PASSWORD` env vars)
  - Endpoints:
    - `/search` - Execute a search query with filters (categories, engines, language, pagination, time range, safe search)
      - Always requests with `format=json` to ensure JSON response
      - Parameters: `q`, `categories`, `engines`, `language`, `pageno`, `time_range`, `safesearch`
      - List params (`categories`, `engines`) are joined as comma-separated strings per SearXNG API spec
    - `/config` - Retrieve instance configuration (engines, categories, defaults)

**Downstream MCP Clients:**
- Model Context Protocol (MCP) clients over Streamable HTTP
  - Transport: Streamable HTTP (MCP remote-transport standard, superseded SSE in 2025-03-26 spec)
  - Protocol: Registered MCP tools via `@mcp.tool()` decorators
  - Tools exposed:
    - `search` - Query upstream SearXNG with typed parameters (query, categories, engines, language, pageno, time_range, safesearch)
    - `list_engines` - Discover engines and categories available on the configured SearXNG instance
  - Auth: Bearer token in `Authorization: Bearer <MCP_API_KEY>` header (required for all requests except `/healthz`)
  - Endpoint: All tool calls routed through `mcp.streamable_http_app()` ASGI application

## Data Storage

**Databases:**
- None - Stateless proxy server, no persistent storage or database connections

**File Storage:**
- None - All data is request/response ephemeral

**Caching:**
- None - No in-memory or external caching layer implemented

## Authentication & Identity

**Auth Provider:**
- Custom bearer-token authentication (shared secret model)
  - Implementation: `BearerAuthMiddleware` in `src/mcp_searxng/server.py`
  - Mechanism: `Authorization: Bearer <MCP_API_KEY>` header validation using `secrets.compare_digest()` for timing-safe comparison
  - Bypass: `/healthz` endpoint unauthenticated (allows health probes without sharing the secret)
  - Error response: 401 Unauthorized with `WWW-Authenticate: Bearer` header

**Upstream Authentication:**
- Optional HTTP basic auth for SearXNG if upstream instance requires it
  - Configured via `SEARXNG_USERNAME` and `SEARXNG_PASSWORD` env vars
  - Passed to `httpx.AsyncClient(auth=...)` constructor in `src/mcp_searxng/searxng_client.py`

## Monitoring & Observability

**Error Tracking:**
- None - No external error tracking service integrated

**Logs:**
- Python standard `logging` module
  - Configured in `src/mcp_searxng/__main__.py` with format: `"%(asctime)s %(levelname)s %(name)s %(message)s"`
  - Log level set from `LOG_LEVEL` env var (default: `INFO`)
  - Server logs to stdout/stderr (suitable for container log drivers and Docker Compose `docker compose logs -f mcp-searxng`)
  - Search queries logged at INFO level with `query`, `categories`, `engines`, `pageno` in `src/mcp_searxng/server.py`

## CI/CD & Deployment

**Hosting:**
- Docker / Docker Compose (canonical deployment)
  - Image: Built from `Dockerfile` (base: `python:3.12-slim`)
  - Service name: `mcp-searxng` in `docker-compose.yml`
  - Restart policy: `unless-stopped`
  - Container user: non-root `mcp` (UID 1001) for security

**CI Pipeline:**
- None - No automated CI/CD pipeline configured in repository

**Build & Push:**
- Local Docker builds via `docker compose up -d --build`
- No container registry integration (builds locally; pushing to registry left to user)

## Environment Configuration

**Required env vars (application refuses to start without these):**
- `SEARXNG_BASE_URL` - Base URL of upstream SearXNG instance (e.g., `https://searx.example.com`)
- `MCP_API_KEY` - Bearer token for MCP client authentication (recommended: 32+ hex characters)

**Optional env vars:**
- `SEARXNG_USERNAME` - HTTP basic auth username for upstream SearXNG
- `SEARXNG_PASSWORD` - HTTP basic auth password for upstream SearXNG
- `SEARXNG_USER_AGENT` - Custom User-Agent header (default: `mcp-searxng/0.1`)
- `SEARXNG_TIMEOUT` - Upstream HTTP timeout in seconds (default: `30.0`)
- `MCP_HOST` - Bind address (default: `0.0.0.0`)
- `MCP_PORT` - Bind port (default: `8000`; also used by docker-compose.yml for host port mapping)
- `LOG_LEVEL` - Python log level (default: `INFO`)

**Secrets location:**
- `.env` file (git-ignored via `.gitignore`, example provided in `.env.example`)
- For Docker Compose: place `.env` in project root; read by `docker-compose.yml` via `env_file: - .env`
- For local development: place `.env` in working directory where `uv run python -m mcp_searxng` is executed

## Webhooks & Callbacks

**Incoming:**
- None - MCP is a synchronous request/response protocol; no webhooks

**Outgoing:**
- None - Server does not initiate outbound connections beyond SearXNG `/search` and `/config` calls

## Network & Connectivity

**Outbound Connections:**
- Upstream SearXNG instance (URL: `SEARXNG_BASE_URL`)
  - Protocol: HTTP/HTTPS (determined by URL scheme)
  - Timeout: `SEARXNG_TIMEOUT` seconds (default: 30)
  - Redirects: Followed automatically (httpx `follow_redirects=True`)
  - User-Agent: `SEARXNG_USER_AGENT` (default: `mcp-searxng/0.1`)
  - Auth: Optional HTTP basic auth if `SEARXNG_USERNAME` and `SEARXNG_PASSWORD` configured

**Inbound Connections:**
- MCP clients via Streamable HTTP
  - Bind: `MCP_HOST:MCP_PORT` (default: `0.0.0.0:8000`)
  - Protocol: HTTP (typically proxied behind TLS-terminating reverse proxy in production)
  - All requests except `/healthz` require `Authorization: Bearer <MCP_API_KEY>`

## Response Handling

**SearXNG Search Response:**
- JSON response parsed by `src/mcp_searxng/searxng_client.py::SearXNGClient.search()`
- Fields returned to MCP client:
  - `results` - List of search result objects (url, title, content, engine, score, publishedDate, thumbnail, img_src depending on engine)
  - `infoboxes` - Rich summary cards (e.g., Wikipedia panels)
  - `answers` - Direct answers when available
  - `suggestions` - Related queries
  - `corrections` - Spelling corrections
  - `unresponsive_engines` - Engines that failed or timed out (engine name and reason)
  - `number_of_results` - Approximate total result count

**SearXNG Config Response:**
- JSON response parsed by `src/mcp_searxng/searxng_client.py::SearXNGClient.config()`
- Fields returned to MCP client:
  - `engines` - Configured engines with categories, shortcuts, paging/time-range/language support, enabled status
  - `categories` - Category names recognized by the instance
  - `default_locale` - Default language/locale
  - `default_doi_resolver` - DOI resolver
  - `safe_search` - Default safe search level
  - `autocomplete` - Autocomplete provider

**Error Handling:**
- httpx `response.raise_for_status()` called on both `/search` and `/config` responses
- HTTP errors propagate as `httpx.HTTPStatusError` exceptions
- No error recovery or fallback logic; errors bubble up to MCP client

---

*Integration audit: 2026-04-09*
