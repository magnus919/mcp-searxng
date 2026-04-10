# mcp-searxng

An MCP (Model Context Protocol) server that exposes a [SearXNG](https://docs.searxng.org/) instance to Claude and other MCP-compatible clients. Deploys as a Docker container, speaks Streamable HTTP, and requires a bearer token on every request.

## What it gives you

Two tools:

- **`search`** — full access to SearXNG's `/search` API with typed arguments (`query`, `categories`, `engines`, `language`, `pageno`, `time_range`, `safesearch`). Returns the parsed JSON payload: `results`, `infoboxes`, `answers`, `suggestions`, `corrections`, `unresponsive_engines`, `number_of_results`.
- **`list_engines`** — returns the instance's `/config` response so a client can discover which engines and categories are actually enabled before running a search.

## Prerequisites

- Docker and Docker Compose
- A reachable SearXNG instance with JSON output enabled. In your SearXNG `settings.yml`:

  ```yaml
  search:
    formats:
      - html
      - json
  ```

  Without this, SearXNG returns `403 Forbidden` for JSON requests.

## Quick start

1. Clone this repository.
2. Copy `.env.example` to `.env` and fill in values:

   ```bash
   cp .env.example .env
   ```

   At minimum set `SEARXNG_BASE_URL`, `MCP_API_KEY` (use a long random string — `openssl rand -hex 32` is fine), and `MCP_PORT`.

3. Start the server:

   ```bash
   docker compose up -d --build
   ```

4. Verify it's up:

   ```bash
   curl http://localhost:${MCP_PORT}/healthz
   ```

   You should see `{"status":"ok"}`. `/healthz` is the only unauthenticated endpoint.

## Environment variables

All configuration is environment-driven. `docker-compose.yml` reads `.env` from the same directory for both container environment and the host port mapping, so there are no hardcoded ports anywhere.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `SEARXNG_BASE_URL` | yes | — | Upstream SearXNG instance URL, e.g. `https://searx.example.com` |
| `MCP_API_KEY` | yes | — | Bearer token clients must present |
| `MCP_HOST` | no | `0.0.0.0` | Bind address inside the container |
| `MCP_PORT` | no | `8000` | Bind port (also used by docker-compose for host mapping) |
| `SEARXNG_USERNAME` | no | — | Basic-auth username if the upstream SearXNG is behind HTTP auth |
| `SEARXNG_PASSWORD` | no | — | Basic-auth password |
| `SEARXNG_USER_AGENT` | no | `mcp-searxng/0.1` | `User-Agent` header sent upstream |
| `SEARXNG_TIMEOUT` | no | `30` | Upstream HTTP timeout, seconds |
| `LOG_LEVEL` | no | `INFO` | Python log level |

## Connecting a client

The server speaks MCP over Streamable HTTP at `http://<host>:<MCP_PORT>/mcp`. Every request (other than `/healthz`) must carry:

```
Authorization: Bearer <MCP_API_KEY>
```

### Claude Code

Add an entry to your MCP client config:

```json
{
  "mcpServers": {
    "searxng": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer your-mcp-api-key-here"
      }
    }
  }
}
```

### Other MCP clients

Any client that supports Streamable HTTP transport with custom request headers will work. Point it at the `/mcp` path on the host and port you're publishing, and include the `Authorization` header.

## Tool reference

### `search`

| Argument | Type | Default | Notes |
|---|---|---|---|
| `query` | string | — (required) | Supports SearXNG operators like `site:github.com` and `!bang` engine shortcuts. |
| `categories` | list of strings | — | One or more of: `general`, `images`, `videos`, `news`, `map`, `music`, `it`, `science`, `files`, `social_media`. |
| `engines` | list of strings | — | Specific engine names; instance-dependent. Use `list_engines` to discover. |
| `language` | string | instance default | `en`, `en-US`, `auto`, etc. |
| `pageno` | integer | `1` | 1-indexed page number. |
| `time_range` | string | — | `day`, `month`, or `year`. Not every engine honors this. |
| `safesearch` | integer | instance default | `0` = off, `1` = moderate, `2` = strict. |

Returns the raw SearXNG JSON response.

### `list_engines`

No arguments. Returns the SearXNG `/config` response, describing available engines, categories, and defaults for this specific instance.

## Development (without Docker)

```bash
uv sync
cp .env.example .env     # then fill in values
uv run python -m mcp_searxng
```

Requires Python 3.12+ and [uv](https://github.com/astral-sh/uv).

Lint and format:

```bash
uv run ruff check .
uv run ruff format .
```

## Architecture

```
src/mcp_searxng/
├── config.py          # pydantic-settings; loads env + .env
├── searxng_client.py  # httpx.AsyncClient wrapper over /search and /config
├── server.py          # FastMCP tools + bearer-auth Starlette middleware
└── __main__.py        # uvicorn entry point
```

See [CLAUDE.md](CLAUDE.md) for a deeper architectural walkthrough aimed at contributors using Claude Code.

## License

Apache License 2.0 — see [LICENSE.md](LICENSE.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
