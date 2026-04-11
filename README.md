# mcp-searxng

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE.md)
[![CI](https://github.com/magnus919/mcp-searxng/actions/workflows/ci.yml/badge.svg)](https://github.com/magnus919/mcp-searxng/actions/workflows/ci.yml)

An MCP server that gives AI agents access to web search through SearXNG.

## What it does

mcp-searxng exposes two MCP tools -- **`search`** and **`list_engines`** -- that let AI agents query a [SearXNG](https://docs.searxng.org/) metasearch engine. It speaks [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports#streamable-http) (the current MCP transport standard) and requires a bearer token on every request. The canonical deployment is Docker Compose, which bundles a SearXNG instance so you can go from zero to working search in under five minutes.

## Quick start

### 1. Clone the repository

```bash
git clone https://github.com/magnus919/mcp-searxng.git
cd mcp-searxng
```

### 2. Generate secrets and create `.env`

```bash
cp .env.example .env

# Generate secrets (Linux/macOS):
sed -i.bak "s/replace-me-generate-with-openssl-rand-hex-32/$(openssl rand -hex 32)/" .env
sed -i.bak "s/replace-me-with-a-long-random-string/$(openssl rand -hex 32)/" .env
rm -f .env.bak
```

Or manually edit `.env` and replace the placeholder values for `MCP_API_KEY` and `SEARXNG_SECRET_KEY`.

### 3. Start the stack

```bash
docker compose up -d
```

This starts both SearXNG (internal, not exposed to the host) and the MCP server. The first start may take a minute while SearXNG initializes its engines.

### 4. Verify

```bash
curl http://localhost:8000/healthz
# {"status":"ok"}
```

### 5. Connect your MCP client

Add an entry to your MCP client configuration. Example for Claude Code:

```json
{
  "mcpServers": {
    "searxng": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer <your-MCP_API_KEY-from-.env>"
      }
    }
  }
}
```

Any MCP client that supports Streamable HTTP transport with custom headers will work. Point it at `/mcp` on the host and port you configured, and include the `Authorization: Bearer <key>` header.

## Using an external SearXNG instance

If you already run SearXNG, you don't need the bundled one. Copy the override example and point `SEARXNG_BASE_URL` in your `.env` to your instance:

```bash
cp docker-compose.override.yml.example docker-compose.override.yml
# Edit .env: set SEARXNG_BASE_URL=https://your-searxng.example.com
docker compose up -d
```

The override disables the bundled SearXNG service and removes the dependency constraint. Your upstream SearXNG must have JSON output enabled in its `settings.yml`:

```yaml
search:
  formats:
    - html
    - json
```

Without this, SearXNG returns `403 Forbidden` for JSON requests.

## stdio transport

For MCP clients that prefer pipe-based transport, run the server in stdio mode:

```bash
python -m mcp_searxng --stdio
```

In stdio mode, JSON-RPC flows over stdin/stdout and all logs go to stderr.

**Note:** `MCP_API_KEY` must still be set in the environment even in stdio mode, because the `Settings` class requires it at startup. Bearer auth is meaningless over a local pipe, so use a dummy value. Example Claude Code configuration for stdio:

```json
{
  "mcpServers": {
    "searxng": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "python", "-m", "mcp_searxng", "--stdio"],
      "env": {
        "SEARXNG_BASE_URL": "http://localhost:8080",
        "MCP_API_KEY": "unused-stdio-mode"
      }
    }
  }
}
```

## Tool reference

### `search`

Search the web via the configured SearXNG instance.

| Argument | Type | Required | Default | Description |
|---|---|---|---|---|
| `query` | string | yes | -- | Search query. Supports SearXNG inline syntax (see below). |
| `categories` | list of strings | no | instance default | One or more of: `general`, `images`, `videos`, `news`, `map`, `music`, `it`, `science`, `files`, `social_media`. |
| `engines` | list of strings | no | all enabled | Specific engine names. Use `list_engines` to discover what this instance has. |
| `language` | string | no | instance default | Language/locale code: `en`, `en-US`, `auto`, etc. |
| `pageno` | integer | no | `1` | 1-indexed page number for pagination. |
| `time_range` | string | no | -- | `day`, `week`, `month`, or `year`. Not every engine honors this. |
| `safesearch` | integer | no | instance default | `0` = off, `1` = moderate, `2` = strict. |
| `timeout_limit` | float | no | -- | Maximum seconds SearXNG should wait for engines. Advisory -- SearXNG may still return partial results from faster engines. |

**Inline query syntax:**

| Syntax | Effect | Example |
|---|---|---|
| `!bang` | Redirect to a specific engine | `!ddg python` |
| `!!bang` | Same, opens in new tab | `!!wiki docker` |
| `:lang` | Override language inline | `python :fr` |
| `<N` | Limit results per engine | `python <3` |
| `site:` | Restrict to a domain | `site:github.com fastmcp` |

**Return value:** The parsed SearXNG JSON response, which includes:

| Key | Description |
|---|---|
| `results` | List of result objects with `url`, `title`, `content`, `engine`, `score`, and engine-specific fields like `publishedDate`, `thumbnail`, `img_src`. |
| `infoboxes` | Rich summary cards (e.g. Wikipedia-style panels). |
| `answers` | Direct answers when the instance can produce them. |
| `suggestions` | Related queries SearXNG thinks might be useful. |
| `corrections` | Spelling corrections. |
| `unresponsive_engines` | Engines that failed or timed out, as `[engine_name, reason]` pairs. |
| `number_of_results` | Approximate total result count across engines. |
| `query` | The query string as interpreted by SearXNG (after expansion). |

### `list_engines`

No arguments. Returns the SearXNG `/config` response describing available engines, categories, default locale, autocomplete provider, and other instance-level settings. Call this before `search` when you need to know which engines or categories the instance supports.

## Environment variables

All configuration is environment-driven. `docker-compose.yml` reads `.env` from the same directory for both the container environment and the host port mapping, so there are no hardcoded ports anywhere.

### Upstream SearXNG

| Variable | Required | Default | Description |
|---|---|---|---|
| `SEARXNG_BASE_URL` | yes | -- | Base URL of the upstream SearXNG instance (e.g. `https://searx.example.com`). When using the bundled `docker-compose.yml`, this is overridden automatically to `http://searxng:8080` inside the container network. |
| `SEARXNG_SECRET_KEY` | yes (compose) | -- | Secret key for the bundled SearXNG instance. Generate with `openssl rand -hex 32`. Only needed when using the bundled `docker-compose.yml`. |
| `SEARXNG_USERNAME` | no | -- | HTTP basic-auth username for the upstream SearXNG, if it sits behind auth. |
| `SEARXNG_PASSWORD` | no | -- | HTTP basic-auth password. Stored as `SecretStr` internally, never logged. |
| `SEARXNG_USER_AGENT` | no | `mcp-searxng/0.1` | `User-Agent` header sent on upstream requests. |

### Upstream timeouts and retries

| Variable | Required | Default | Description |
|---|---|---|---|
| `SEARXNG_CONNECT_TIMEOUT` | no | `5` | Seconds to wait for a TCP connection to upstream SearXNG. |
| `SEARXNG_READ_TIMEOUT` | no | `15` | Seconds to wait for response data after the connection is established. |
| `SEARXNG_WRITE_TIMEOUT` | no | `5` | Seconds to wait for sending the request body. |
| `SEARXNG_POOL_TIMEOUT` | no | `5` | Seconds to wait for a connection from the pool. |
| `SEARXNG_MAX_RETRIES` | no | `3` | Maximum retry attempts for transient upstream errors (`ConnectError`, `ReadTimeout`, `502`/`503`/`504`). `4xx` errors are never retried. |
| `SEARXNG_TOTAL_BUDGET` | no | `30` | Total wall-time budget in seconds for a single tool call including all retries. Set this below your MCP client's tool timeout to avoid client-side abandonment. |

### MCP server

| Variable | Required | Default | Description |
|---|---|---|---|
| `MCP_API_KEY` | yes | -- | Bearer token clients must present in the `Authorization` header. Generate with `openssl rand -hex 32` (64 hex chars = 256 bits of entropy). **Never commit to version control.** The `.env` file is in `.gitignore`. |
| `MCP_HOST` | no | `127.0.0.1` | Bind address. Defaults to localhost-only. The bundled `docker-compose.yml` sets this to `0.0.0.0` so the container listens on all interfaces. |
| `MCP_PORT` | no | `8000` | Bind port. Also used by `docker-compose.yml` for the host port mapping (`${MCP_PORT}:${MCP_PORT}`), so changing it here changes both sides. |
| `MCP_ALLOWED_ORIGINS` | no | `*` | Comma-separated allowed `Origin` header values. `*` allows all origins (suitable for non-browser MCP clients). Restrict if browser-based clients connect directly. |
| `RATE_LIMIT_PER_MINUTE` | no | `60` | Maximum requests per minute per client IP. `/healthz` and `/readyz` are exempt. |
| `MCP_FORWARDED_ALLOW_IPS` | no | `` (empty) | Comma-separated trusted proxy IPs for `X-Forwarded-For`. When set, the real client IP is extracted from the forwarded header for rate limiting and logging. Empty disables proxy header processing. |
| `QUERY_MAX_LENGTH` | no | `2048` | Maximum allowed length for search query strings. Queries exceeding this are rejected before reaching upstream SearXNG. |

### Logging

| Variable | Required | Default | Description |
|---|---|---|---|
| `LOG_LEVEL` | no | `INFO` | Log level: `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `LOG_FORMAT` | no | `text` | Log output format. `json` for machine-parseable NDJSON (recommended for containers and log aggregation). `text` for human-readable console output. |

## Threat model

### Bearer token entropy

The server requires a bearer token (`MCP_API_KEY`) on every request except `/healthz`. Generate at least 32 bytes of randomness:

```bash
openssl rand -hex 32
```

This produces 64 hex characters (256 bits of entropy). The token is compared using `secrets.compare_digest` for timing-safe comparison, so an attacker cannot use response timing to guess the token character by character. The token is never logged at any log level.

### Origin validation

The server validates the `Origin` header against `MCP_ALLOWED_ORIGINS` per the MCP spec (2025-03-26). The default is `*` (allow all), which is suitable for non-browser MCP clients (CLI tools, AI agents). If browser-based clients connect directly to the server, restrict `MCP_ALLOWED_ORIGINS` to your trusted origins. Requests with no `Origin` header are allowed (non-browser clients typically do not send one).

### DNS rebinding defense

`MCP_HOST` defaults to `127.0.0.1` (localhost-only binding). The bundled Docker Compose overrides this to `0.0.0.0` so the container accepts connections from the host network. If you run the server behind a reverse proxy, keep `MCP_HOST=127.0.0.1` and restrict `MCP_ALLOWED_ORIGINS` to prevent DNS rebinding attacks where a malicious website tricks a browser into sending requests to a local service.

### Reverse proxy configuration

The server expects TLS termination at a reverse proxy (Caddy, Traefik, Nginx). Set `MCP_FORWARDED_ALLOW_IPS` to your proxy's IP address so the rate limiter keys on the real client IP rather than the proxy's IP. Without this, all clients behind the proxy share one rate-limit bucket.

### Health endpoints

- **`/healthz`** -- Unauthenticated shallow liveness probe. Returns `{"status": "ok"}` immediately. Safe to expose to orchestrators (Docker, Kubernetes) without holding the bearer token.
- **`/readyz`** -- Authenticated deep readiness check. Probes upstream SearXNG reachability. Requires the bearer token because it performs real upstream work. Do not expose without authentication.

### Rate limiting

Per-IP token bucket rate limiter, default 60 requests per minute. `/healthz` and `/readyz` are exempt. When the limit is exceeded, the server returns `429 Too Many Requests` with a `Retry-After: 60` header. Behind a reverse proxy, configure `MCP_FORWARDED_ALLOW_IPS` so rate limiting uses the real client IP.

### Query privacy

At `INFO` log level, search queries are logged as `query_len=N query_sha1=<12-char-prefix>` -- the query length and a truncated SHA1 hash for correlation without exposing the actual search text. The raw query string appears only at `DEBUG` level. Avoid running `DEBUG` in production if query privacy matters.

### Container security

The Docker image runs as a non-root system user `mcp` (UID 1001) with no additional Linux capabilities. The base image is `python:3.12-slim` with a pinned digest for reproducible builds.

## Not affiliated with other mcp-searxng projects

This project is not affiliated with [ihor-sokoliuk/mcp-searxng](https://github.com/ihor-sokoliuk/mcp-searxng) (a TypeScript MCP server for SearXNG) or the [`mcp-searxng` package on PyPI](https://pypi.org/project/mcp-searxng/) (published by a different author). This project distributes exclusively as a Docker container on GHCR.

## Architecture

```
src/mcp_searxng/
+-- config.py          # pydantic-settings; loads env + .env
+-- logging.py         # structlog configuration
+-- searxng_client.py  # httpx.AsyncClient wrapper over /search and /config
+-- server.py          # FastMCP tools + pure ASGI middleware stack
+-- __main__.py        # entry point (HTTP and stdio)
```

See [CLAUDE.md](CLAUDE.md) for a deeper architectural walkthrough aimed at contributors using Claude Code.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full development setup and workflow.

Quick local dev loop:

```bash
uv sync                        # Create venv, install deps
cp .env.example .env           # Then fill in values
uv run python -m mcp_searxng   # Run the server
```

Requires Python 3.12+ and [uv](https://github.com/astral-sh/uv).

## License

Apache License 2.0 -- see [LICENSE.md](LICENSE.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
