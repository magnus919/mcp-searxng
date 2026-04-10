# Testing

**Analysis Date:** 2026-04-09

## Current State — No Automated Tests

**There is no test suite.** This is not a gap in the map; it is the honest state of the repo.

**Verified absence:**
- No `tests/` directory at repo root
- No `test_*.py` or `*_test.py` files anywhere in `src/`
- No `conftest.py`
- No pytest config in `pyproject.toml` (no `[tool.pytest.ini_options]`)
- No pytest or testing deps in `pyproject.toml` (neither `dependencies` nor `[project.optional-dependencies].dev`)
- `CLAUDE.md` states explicitly: *"There is no automated test suite yet."*

**No CI pipeline** is committed either:
- No `.github/workflows/` directory
- No `.gitlab-ci.yml`, `azure-pipelines.yml`, `circleci`, etc.

This is a single-commit pre-production repo. Testing is the highest-leverage hardening task before the server should be treated as production-ready.

## Current Validation Surface

What the repo does have for validation today:

- **Manual liveness check** via the Docker healthcheck (`docker-compose.yml` lines 13-22), which hits `/healthz` every 30 seconds using an inline Python one-liner.
- **Manual smoke test** documented in `README.md` and `CLAUDE.md`:
  ```bash
  curl http://localhost:${MCP_PORT}/healthz
  # → {"status":"ok"}
  ```
- **Ruff lint** (`uv run ruff check .`) catches syntax and style issues but is not a test.
- **Startup validation** — `pydantic-settings` fails the process at import time if required env vars are missing. This is the only automated behavioral guarantee in place today.

## What Should Be Tested (Priority Order)

These are the highest-value behaviors to cover when a test suite is added. Ordered by blast radius, not complexity.

### 1. Bearer auth middleware — **critical, security-sensitive**

`src/mcp_searxng/server.py:127-151` (`BearerAuthMiddleware`)

- **No `Authorization` header** → 401 with `WWW-Authenticate: Bearer`
- **Malformed `Authorization` header** (missing `Bearer ` prefix, wrong scheme) → 401
- **Wrong token** → 401, no timing leak
- **Correct token** → request proceeds to the wrapped app
- **`/healthz` with no header** → 200 `{"status":"ok"}` (auth bypass works)
- **`/healthz` with wrong header** → 200 (bypass is unconditional — verify behavior matches intent)

### 2. Settings required-field validation

`src/mcp_searxng/config.py:20,45`

- Missing `SEARXNG_BASE_URL` → `ValidationError` at `Settings()` construction
- Missing `MCP_API_KEY` → `ValidationError`
- Both present → `Settings` constructs cleanly
- `MCP_API_KEY` is wrapped in `SecretStr` (not exposed via `repr`)

### 3. `SearXNGClient.search` parameter handling

`src/mcp_searxng/searxng_client.py:37-56`

- `None` params are dropped (not sent as empty strings)
- `list` params joined with commas (`["a", "b"]` → `"a,b"`)
- `format=json` is always injected, even if caller didn't pass it
- Upstream 4xx/5xx raises `httpx.HTTPStatusError` (bubbles up, not swallowed)
- Base URL trailing slash is normalized (`/search` joins correctly)

### 4. `SearXNGClient.config`

`src/mcp_searxng/searxng_client.py:58-66`

- Calls `/config` and returns parsed JSON
- Upstream error raises `HTTPStatusError`

### 5. `search` tool end-to-end

`src/mcp_searxng/server.py:50-104`

- Passes `query` through as `q` (note the rename: `query` → `q`)
- `categories` list is forwarded to the client
- Defaults (`pageno=1`) are applied when not provided
- Invalid `Literal` values are rejected by FastMCP's schema layer before the function body runs (this is a framework behavior worth pinning with a test)

### 6. `list_engines` tool

`src/mcp_searxng/server.py:107-124`

- Calls `client.config()` and returns the dict unchanged

### 7. ASGI app assembly

`src/mcp_searxng/server.py:154-161` (`build_app`)

- Returns an ASGI callable
- `BearerAuthMiddleware` is attached with the configured `mcp_api_key`
- The assembled app routes `/healthz` and MCP paths correctly

## Recommended Testing Stack

**If/when a suite is added, the idiomatic choice for this stack is:**

| Tool | Purpose |
|------|---------|
| `pytest` | Test runner |
| `pytest-asyncio` | `async def` test functions for async code paths |
| `httpx.AsyncClient` | In-process ASGI test client (built into httpx) |
| `respx` or `pytest-httpx` | Mock upstream SearXNG responses without a real server |

**Why this stack:**
- `pytest` is the default for modern Python; `ruff` already knows about it implicitly.
- `httpx.AsyncClient(transport=httpx.ASGITransport(app=...))` hits the ASGI app in-process — no running uvicorn, no real network. This is the right client for testing `BearerAuthMiddleware` and the full tool request path.
- `respx` intercepts `httpx` calls at the transport layer, so `SearXNGClient` can be tested against canned SearXNG responses without a live instance.
- `pytest-asyncio` is required because all the code under test is async.

**Dev dependency block to add** (when ready):

```toml
[project.optional-dependencies]
dev = [
    "ruff>=0.6",
    "pytest>=8",
    "pytest-asyncio>=0.23",
    "respx>=0.21",
]
```

This is a recommendation, not current state. Record it as a decision when the first test phase is planned.

## Suggested Test Layout (When Added)

```
tests/
├── conftest.py              # Settings fixture with dummy SEARXNG_BASE_URL + MCP_API_KEY
├── test_config.py           # Settings validation
├── test_searxng_client.py   # Client with respx-mocked upstream
├── test_auth_middleware.py  # BearerAuthMiddleware via ASGITransport
├── test_search_tool.py      # search() end-to-end with respx-mocked /search
├── test_list_engines_tool.py  # list_engines() end-to-end with respx-mocked /config
└── test_healthz.py          # /healthz bypass
```

## Coverage Goal (Aspirational)

For a four-file package with security-sensitive auth, 90%+ line coverage is a reasonable initial target. The auth middleware specifically should be at 100% — every branch of `BearerAuthMiddleware.dispatch` should be exercised.

## Non-Goals

- **End-to-end tests against a real SearXNG instance** — out of scope for unit tests. A separate integration job (manual or CI-optional) can spin up the canonical `searxng/searxng` Docker image and point the MCP server at it, but the primary suite should use mocked upstream.
- **Load testing** — not a v1 concern. The server is a thin proxy; throughput is bounded by upstream SearXNG and `httpx.AsyncClient`, both well-understood.
- **Property-based testing** — overkill for a proxy. Straight example-based tests are sufficient.

---

*Testing analysis: 2026-04-09*
