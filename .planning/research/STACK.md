# Stack Research

**Domain:** Production hardening of a Python FastMCP + Streamable HTTP server (brownfield v1 milestone)
**Researched:** 2026-04-09
**Overall Confidence:** HIGH

---

## Scope Note — Read This First

This document covers ONLY the **gap-fillers** for the v1 hardening milestone. The existing stack (Python 3.12, `mcp[cli]>=1.2.0` / FastMCP, Starlette, httpx, pydantic-settings, uvicorn, ruff, Docker Compose) is **not re-researched** — see `.planning/codebase/STACK.md` for that inventory. Every recommendation here is something to **add on top of** the existing four-file package (`config.py`, `searxng_client.py`, `server.py`, `__main__.py`).

Recommendations are made with the **Docker/Linux operator** user in mind, not a career Python engineer. Where two libraries are roughly equivalent, the boring/well-documented one wins.

---

## Recommended Stack

### Core Additions (dev-dependency group)

| Technology | Floor | Purpose | Why Recommended |
|------------|-------|---------|-----------------|
| `pytest` | `>=8.3` | Test runner | Defacto-standard Python test runner. Already assumed by the existing `.planning/codebase/TESTING.md`. Latest is 9.0.3 (Feb 2026) but a `>=8.3` floor covers both 8.x and 9.x without pinning ahead of ecosystem. |
| `pytest-asyncio` | `>=0.24` | `async def` test functions | Required — every code path in this package is `async` (httpx.AsyncClient, FastMCP tool handlers, BearerAuthMiddleware). Latest is 1.1.0 (Jul 2025); setting the floor at `0.24` covers the `asyncio_mode = "auto"` config convention the project will use. |
| `respx` | `>=0.22` | Mock upstream SearXNG at the httpx transport layer | Intercepts `httpx.AsyncClient` calls without any code changes to `SearXNGClient`. Alternative `pytest-httpx` exists but respx is the more widely adopted choice for async httpx testing and was already called out in `.planning/codebase/TESTING.md`. Latest is 0.23.1 (Apr 2026). |
| `stamina` | `>=25.2` | Production retries for upstream httpx calls | Opinionated wrapper around `tenacity` by hynek (the author of `structlog`, `attrs`). Ships sane defaults (exponential backoff + jitter, bounded attempts, bounded total time), async-native, preserves type hints, and has a dedicated `stamina.retry` decorator. For an owner who is not a Python engineer this is dramatically safer than raw tenacity. Latest is 25.2.0 (Dec 2025). |
| `structlog` | `>=25.4` | JSON structured logging + request context | Integrates cleanly with stdlib logging (and therefore with uvicorn's own loggers) via `structlog.stdlib.ProcessorFormatter`. Lets you ship either JSON or console-friendly output behind a `LOG_FORMAT=json\|text` env flag without maintaining two logging stacks. Latest is 25.5.0 (Oct 2025). |
| `slowapi` | `>=0.1.9` | Per-IP rate limit on `/mcp` | Native Starlette support (not just FastAPI). Decorator-based, in-memory backend by default, Redis optional. Well-established (adapted from flask-limiter). Not glamorous, but it is the boring choice that matches the "single container, no external dependencies" deployment model. Latest is 0.1.9 (Feb 2024) — slow-moving but stable and widely used. |

Everything in this table goes into `[project.optional-dependencies].dev` in `pyproject.toml`. `slowapi` is borderline — it is a **runtime** dependency because the middleware runs in production. It belongs in `dependencies`, not `dev`.

### Runtime Additions (main dependencies)

| Technology | Floor | Purpose | Why Recommended |
|------------|-------|---------|-----------------|
| `stamina` | `>=25.2` | Upstream retry wrapper inside `SearXNGClient` | Runs in production against the live SearXNG upstream, not just in tests. |
| `structlog` | `>=25.4` | JSON logger configured at startup in `__main__.py` | Runs in production. Dev-only text format is selected via `LOG_FORMAT=text`. |
| `slowapi` | `>=0.1.9` | Limiter + decorator applied to tool-call endpoints | Runs in production to enforce per-IP rate limits on the `/mcp` path. |

### Development / Release Tooling

| Tool | Purpose | Notes |
|------|---------|-------|
| `uv` (existing) | Package manager + lockfile | Commit `uv.lock` to the repo (see §7 below). No change to the tool itself. |
| `ruff` (existing) | Lint + format | Existing config is fine. Add `tests/` to the ruff target once the suite lands. |
| GitHub Actions | CI + release pipeline | Free tier for public repos. Free-tier is effectively unlimited minutes. |
| Renovate **or** Dependabot | Automated base-image digest bumps | Either works for Docker FROM pinning. Dependabot is native GitHub (zero setup); Renovate has richer control. Recommend **Dependabot** for this project — it is the boring/native choice. |

---

## Per-Dimension Deep Dive

### 1. Testing Stack — **HIGH confidence**

**Recommendation:** `pytest>=8.3` + `pytest-asyncio>=0.24` + `respx>=0.22` + the built-in `httpx.AsyncClient(transport=httpx.ASGITransport(app=...))`.

**Rationale per choice:**

- **`httpx.ASGITransport` for auth middleware and end-to-end tool tests.** This transport hits the ASGI app in-process — no bound port, no running uvicorn, no network. It is built into httpx, so there is zero additional dependency. It is the correct client for exercising `BearerAuthMiddleware.dispatch` against a real assembled app from `build_app()`. Starlette's own `TestClient` is an option but it is sync-only (it wraps an event loop internally), and the rest of the codebase is async-first, so `AsyncClient` + `ASGITransport` is the cleaner fit.

- **`respx` for upstream `SearXNGClient` tests.** respx intercepts httpx requests at the transport layer and lets tests register canned responses for specific URLs. This means `SearXNGClient.search()` can be tested against a stubbed upstream without a running SearXNG. It preserves the real production code path — no mocking of `SearXNGClient` itself, only its outgoing requests. The alternative `pytest-httpx` offers a fixture-based API but has slightly weaker matcher semantics and less mindshare in the async httpx community.

- **`pytest-asyncio` in `auto` mode.** Set `asyncio_mode = "auto"` in `[tool.pytest.ini_options]` so every `async def test_*` function is automatically treated as an async test — no per-test `@pytest.mark.asyncio` decorator needed. This reduces boilerplate for a small test suite written by a non-specialist.

**In-process ASGI pattern (no port binding):**

```python
import httpx
import pytest
from mcp_searxng.server import build_app

@pytest.fixture
async def client():
    app = build_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

async def test_healthz_bypasses_auth(client):
    response = await client.get("/healthz")
    assert response.status_code == 200

async def test_mcp_requires_auth(client):
    response = await client.post("/mcp", json={})
    assert response.status_code == 401
```

This pattern covers every row in `.planning/codebase/TESTING.md` §"What Should Be Tested" without needing uvicorn, Docker, or a live SearXNG. `respx` layers on top for the `SearXNGClient` unit tests.

**What NOT to use:** `requests` / `requests-mock` (sync-only, wrong client library); `aioresponses` (targets `aiohttp`, not httpx); `unittest.mock` to patch `SearXNGClient` methods (leaks implementation details).

**Fits into which layer:** All four layers of the existing architecture are testable via this stack. Transport/Auth tests use `ASGITransport`; Tool/MCP tests use `ASGITransport` + `respx`; Client tests use `respx` directly; Configuration tests use plain `pytest` + `monkeypatch` for env vars.

---

### 2. Rate Limiting — **MEDIUM confidence**

**Recommendation:** `slowapi>=0.1.9` with the default in-memory backend.

**Rationale:**

- The existing `BearerAuthMiddleware` is already Starlette-native, and slowapi supports Starlette directly (not just FastAPI) — no framework swap required.
- The deployment model is a **single container**. In-memory storage is the correct default: it costs nothing, adds no operational dependency, and resets cleanly on container restart. Redis would be a premature ask on an owner who explicitly is not a Python engineer.
- slowapi uses `get_remote_address` as its default key function, which reads `request.client.host` — this is correct for the intended LAN deployment where there is no reverse proxy. If operators front the server with Caddy/Traefik/Nginx, they must configure `X-Forwarded-For` handling explicitly (see gotcha below).
- Rate-limit buckets can be expressed as human-readable strings (`"30/minute"`, `"5/second"`), which matches the "operator not Python engineer" constraint.

**MCP-specific gotchas:**

1. **`/healthz` must stay unrate-limited.** The Docker healthcheck polls `/healthz` every 30 seconds — if slowapi's bucket applies globally, a healthcheck flap could lock out the bucket. The existing `BearerAuthMiddleware` already short-circuits `/healthz`; slowapi's per-endpoint decorator model means rate limits only apply where explicitly decorated, so `/healthz` remains free by default. This is actually an argument *for* decorator-based slowapi over a middleware-style rate limiter.

2. **Streamable HTTP keeps POSTs on one path (`/mcp`).** Unlike REST APIs, there is only one "endpoint" to rate-limit. A global limit on `/mcp` is the whole story — no per-tool granularity at the HTTP layer. This is fine.

3. **Reverse-proxy X-Forwarded-For trap.** If an operator ever puts this behind nginx/Caddy without passing `X-Forwarded-For`, `request.client.host` will always be `127.0.0.1`, making the rate limit effectively global. Document this in the README rate-limiting section.

4. **slowapi + ASGI middleware mode vs decorator mode.** The library offers both. **Use decorator mode** — it is the documented happy path and avoids middleware ordering fights with the existing `BearerAuthMiddleware`.

**Alternatives considered:**

| Library | Why not |
|---------|---------|
| `asgi-ratelimit` | Smaller community, older, not actively maintained in 2025-2026. |
| `fastapi-limiter` | FastAPI-specific, Redis-mandatory. Wrong fit. |
| `limits` (raw) | slowapi is built on top of `limits`; using `limits` directly means hand-rolling the Starlette integration. |
| Reverse-proxy rate limiting (Caddy/Nginx/Traefik) | Valid but shifts burden to the operator. Out of scope for v1 defaults — document as an option in the README. |

**Confidence MEDIUM not HIGH because:** slowapi's release cadence is slow (v0.1.9 is from Feb 2024) and the ASGI-middleware vs decorator story inside slowapi is not as crisply documented as e.g. stamina's retries. It works, but the integration pattern is something to verify with a spike before committing the whole v1 milestone to it.

**Fits into which layer:** Transport/Auth layer. Instantiate the `Limiter` at module scope next to `mcp`, register the `RateLimitExceeded` exception handler in `build_app()`, and apply `@limiter.limit("30/minute")` to the tool-call path. (Note: because FastMCP owns the `/mcp` route, the cleanest attachment point is likely a thin Starlette middleware wrapper — the spike should confirm whether the decorator API or the ASGI-middleware API of slowapi is the better fit against FastMCP's existing routing.)

---

### 3. Retries / Resilience — **HIGH confidence**

**Recommendation:** `stamina>=25.2` wrapped around `SearXNGClient.search()` and `SearXNGClient.config()`.

**Rationale:**

Production httpx clients in 2025-2026 have four common retry approaches. Here is the honest comparison:

| Approach | Pros | Cons | Verdict |
|----------|------|------|---------|
| **`httpx.HTTPTransport(retries=N)`** | Zero dependency. Built in. | **Only retries `ConnectError` / `ConnectTimeout`.** Does not retry read timeouts, pool errors, or 5xx responses. Documented limitation: "for other retry behaviors (read/write errors, 503 responses, etc.) use a general-purpose retry library like tenacity." | Use as a **complement**, not the whole story. Set `retries=2` on the transport for cheap connect-retry. |
| **Raw `tenacity`** | Maximum control. Async-native. Mature. | Too many knobs for a non-Python-engineer owner. Easy to forget jitter, to set unbounded retries, or to retry on overly broad exceptions. | Avoid direct use — let stamina wrap it. |
| **`stamina`** | Opinionated tenacity wrapper by hynek. Sane defaults: exponential backoff **with jitter**, bounded attempts, bounded total time, async-native, type-hint preserving. `@stamina.retry(on=httpx.HTTPError, attempts=3)` is a one-liner. Has built-in Prometheus + structlog instrumentation hooks for future observability. | Slightly less flexible than raw tenacity for exotic cases. | **Chosen.** |
| **`hishel`** | RFC 9111 HTTP caching for httpx. | Wrong tool for the job — this is a caching library, not a retry library. Useful for the `list_engines` cache concern (see §"Optional extras" below) but does not address transient-failure retries. | Orthogonal — consider separately for `/config` cache. |

**What to retry on:**

```python
import httpx
import stamina

@stamina.retry(
    on=(httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError),
    attempts=3,
    wait_initial=0.1,
    wait_max=2.0,
    wait_jitter=0.5,
)
async def _search(self, **params) -> dict:
    response = await self._client.get("/search", params=params)
    response.raise_for_status()
    return response.json()
```

Critical rule from `.planning/PROJECT.md` Active list and `.planning/codebase/CONCERNS.md`:

> Only retry on `ConnectError`, `ReadTimeout`, and specific 5xx codes. **Never retry on 4xx.**

stamina's `on=` tuple handles the connection/timeout side cleanly. For 5xx-specific retries, either:
- Check `response.status_code` inside the wrapped function and raise a custom `TransientUpstreamError` (which stamina can retry on), OR
- Catch the specific 5xx from `raise_for_status()` and re-raise as a retryable exception.

The first approach is clearer. Document the chosen pattern in code comments.

**Granular timeouts (separate from retries):**

Per `.planning/codebase/CONCERNS.md` medium concern, also switch from `httpx.Timeout(settings.searxng_timeout)` to:

```python
httpx.Timeout(
    connect=5.0,
    read=settings.searxng_timeout,   # the existing 30s default stays here
    write=5.0,
    pool=5.0,
)
```

This is not a new dependency — it is correct use of the httpx client already in the stack. Ship it in the same PR as the stamina retry wrapper.

**Alternatives considered:** See table above.

**What NOT to use:** `backoff` (older, less active than stamina/tenacity), `retrying` (unmaintained since ~2016), bare `while True` loops.

**Fits into which layer:** Client layer (`src/mcp_searxng/searxng_client.py`). The retry decorator wraps the two public methods. Tool handlers in `server.py` do not need to know retries are happening.

---

### 4. Structured Logging — **HIGH confidence**

**Recommendation:** `structlog>=25.4` configured to route **both** structlog and stdlib logs (including uvicorn's) through a single JSON renderer, behind a `LOG_FORMAT=json|text` env flag.

**Rationale:**

The choice is between three real options:

| Option | Pros | Cons |
|--------|------|------|
| **`structlog`** | First-class Python logging library. Bound context loggers (attach `request_id` once, every subsequent log line inherits it). Processor pipeline for redaction / reshaping. Integrates with stdlib logging via `ProcessorFormatter`, which means uvicorn's access logs ride through the same formatter — one JSON format across the whole process. Console-friendly renderer for dev (`ConsoleRenderer`), JSON renderer for prod (`JSONRenderer`) — both ship in the library. Written and maintained by hynek (also stamina, attrs). |
| **stdlib `logging` + `python-json-logger`** | Zero new API to learn — just a formatter. Actively maintained (v4.1.0, March 2026) under new ownership by Nicholas Hairs. | No bound context. Every log call has to thread `extra={}` manually. For per-request `request_id`, `client_ip`, `duration_ms` fields, this gets verbose fast. |
| **`loguru`** | Pleasant API. | Monkey-patches stdlib logging globally, which interacts weirdly with uvicorn's own logger configuration. Not recommended for a library-shaped project that imports uvicorn. |

**Why structlog wins for this project specifically:**

1. **The Active requirements in `PROJECT.md` call for per-request `method`/`path`/`client_ip`/`status`/`duration_ms`/`tool_name` fields.** structlog's bound loggers (`log = log.bind(request_id=..., client_ip=...)`) are the right shape. python-json-logger makes you pass those through `extra=` on every call.

2. **Uvicorn integration.** The standard `ProcessorFormatter` pattern (`structlog.stdlib.ProcessorFormatter.wrap_for_formatter` + `foreign_pre_chain`) lets uvicorn's `uvicorn.access` and `uvicorn.error` loggers emit JSON through the same formatter as app code. This means **one log format, one parser, one Grafana/Loki dashboard** — not two.

3. **`LOG_FORMAT=text` gets the `ConsoleRenderer`** which produces colored human-readable output for local dev. Ship both in the same codebase with a single `if` at startup. `python-json-logger` requires you to maintain a separate text formatter for dev mode.

4. **Redaction processors.** The `query` field needs to be demoted to DEBUG per `CONCERNS.md`. structlog's processors let you write a one-line processor that redacts/hashes sensitive fields uniformly. With stdlib logging you do it per log call.

**Recommended setup sketch:**

```python
import logging
import structlog

def configure_logging(level: str, format: str) -> None:
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if format == "json":
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Route uvicorn's access log through the same pipeline
    for uv_logger_name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        uv_log = logging.getLogger(uv_logger_name)
        uv_log.handlers.clear()
        uv_log.propagate = True
```

Call `configure_logging(settings.log_level, settings.log_format)` in `__main__.main()` before building the app.

**Request context middleware:** Add a thin Starlette middleware (or extend `BearerAuthMiddleware`) that binds `request_id`, `client_ip`, `method`, `path` via `structlog.contextvars.bind_contextvars()` on entry and computes `duration_ms` on exit. This gives you per-request fields on every log line automatically — including uvicorn access log lines, if you set `propagate=True` as shown above.

**Optional add-on:** `asgi-correlation-id>=4.3` provides a drop-in `X-Request-ID` correlation middleware that integrates with structlog's contextvars out of the box. Latest is 4.3.4 (Oct 2024) — stable, widely used. Skip unless the correlation-ID feature is explicitly wanted; otherwise roll the binding into a small custom middleware (easier to reason about for the owner).

**What NOT to use:** `loguru` (monkey-patches stdlib), plain `print()` to stdout, `json.dumps()` inside log calls (bypasses the logging pipeline, can't be filtered/redirected).

**Fits into which layer:** Entry Point layer (`__main__.py`) for the one-time configuration call. Transport/Auth layer (`server.py`) for the per-request contextvars binding middleware. Every other layer just imports `structlog` and calls `log = structlog.get_logger()`.

---

### 5. Release Tooling (GitHub Actions → GHCR) — **HIGH confidence**

**Recommendation:** Official `docker/*` action suite, with `astral-sh/setup-uv` for the Python side. Pin to major-version tags — this is the documented idiomatic choice.

**Canonical action versions (verified on GitHub Marketplace, April 2026):**

| Action | Pin | Purpose |
|--------|-----|---------|
| `actions/checkout@v4` | `@v4` | Check out repo. |
| `astral-sh/setup-uv@v8` | `@v8` | Install `uv`, restore `uv.lock`-based cache. v8.0.0 is current. |
| `docker/setup-qemu-action@v4` | `@v4` | QEMU binfmt registration for cross-arch builds (arm64 on amd64 runners). |
| `docker/setup-buildx-action@v4` | `@v4` | Configure Buildx builder. v4.0.0 is current. |
| `docker/login-action@v4` | `@v4` | Authenticate to GHCR using `GITHUB_TOKEN`. v4 is current. |
| `docker/metadata-action@v6` | `@v6` | Derive image tags + OCI labels from git ref. v6 is current. |
| `docker/build-push-action@v7` | `@v7` | Actually build + push multi-platform image. v7.0.0 is current. |

**Why this set:**

- **Official Docker actions are the reference implementation.** They are maintained by Docker Inc., used by every major open-source project that publishes containers from GitHub Actions, and documented exhaustively. For an operator-audience project, following the documented happy path means fewer questions in the issue tracker.

- **`docker/metadata-action@v6` handles semver tagging declaratively.** On a `v1.2.3` tag push, it will automatically produce `1.2.3`, `1.2`, `1`, and `latest` tags with a one-liner `tags:` config block — no custom shell. On main-branch commits it produces `main` and `sha-<short>`. This is exactly what `PROJECT.md` asks for under "GHCR release pipeline."

- **`docker/setup-qemu-action` + `docker/setup-buildx-action`** together enable `linux/amd64,linux/arm64` builds on a single free-tier `ubuntu-latest` runner. No self-hosted ARM runner needed. arm64 builds will be emulated (slower) but correct — acceptable for the intended release cadence.

- **`astral-sh/setup-uv@v8`** is the official Astral action for uv. It caches based on `uv.lock`, which makes the CI `ruff + pytest` step consistent with what local dev does. Released in 2025, v8 is the current major.

**Why pin to major (`@v4`) not commit SHA:**

OpenSSF and GitHub's own hardening guide recommend SHA-pinning for supply-chain security. For a single-maintainer project with a Docker/Linux-operator audience, SHA-pinning introduces maintenance burden without a clear threat model improvement — and it breaks the documented happy path. **Recommend major-tag pinning** (`@v7`, `@v4`, etc.) as the default, with a note in `CONTRIBUTING.md` that SHA-pinning is a valid alternative for supply-chain-sensitive users.

**Two-workflow layout (recommended):**

1. **`.github/workflows/ci.yml`** — runs on every PR and push to main: `ruff check`, `ruff format --check`, `pytest`, `docker build` (no push, smoke only). Uses `setup-uv` + `build-push-action` with `push: false`.

2. **`.github/workflows/release.yml`** — triggers on `push: tags: ['v*']`. Does the full multi-arch build + push to `ghcr.io/magnus919/mcp-searxng` with `metadata-action` for the tag set.

Keep them separate so a flaky test run on main doesn't delay a release, and a bad release doesn't block PRs.

**Alternatives considered:**

| Alternative | Why not |
|-------------|---------|
| `nerdctl` / `podman-build` actions | Less mature, smaller ecosystem, no operator recognition. |
| Custom `docker buildx` shell | Works but reinvents what `metadata-action` gives you for free. |
| Multi-runner matrix (native amd64 + native arm64 via separate runners, then manifest merge) | Faster arm64 builds, but GitHub's free-tier arm64 runners became generally available in 2025 and the setup is still more complex than QEMU for a project that releases rarely. Defer until release time becomes a complaint. |
| `ko` / `apko` | Go-oriented, wrong ecosystem fit. |

**Confidence HIGH because:** all versions above are verified on GitHub Marketplace as of April 2026, and the `docker/*` + `setup-uv` combo is the documented happy path in the official docs for both projects.

**Fits into which layer:** Project infrastructure, not code. Two files under `.github/workflows/`.

---

### 6. Stdio Transport Entry Point — **HIGH confidence**

**Recommendation:** Add a CLI flag to `__main__.py` that dispatches to `mcp.run(transport="stdio")` when set, otherwise runs the existing uvicorn HTTP server.

**How the MCP Python SDK supports this:**

`FastMCP` exposes a single synchronous `run(transport: Literal["stdio","sse","streamable-http"])` method that internally delegates to the correct async transport runner via `anyio.run()`. **Tool registrations are bound to the `FastMCP` instance at decoration time, so the same `@mcp.tool()` functions are available regardless of which transport is active** — there is no transport-specific tool registration. This is the exact pattern `PROJECT.md` wants.

**Key implication:** the stdio transport does **not** go through `build_app()`, the `BearerAuthMiddleware`, or uvicorn at all. Stdio is bearer-token-free because stdio MCP clients communicate over their own stdin/stdout pipe — there is no network surface to authenticate. This is by design in the MCP spec.

**Recommended entry-point sketch:**

```python
# src/mcp_searxng/__main__.py
import argparse
import sys

def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp-searxng")
    parser.add_argument(
        "--stdio",
        action="store_true",
        help="Run over stdio instead of Streamable HTTP (for MCP clients that only speak stdio)",
    )
    args = parser.parse_args()

    from mcp_searxng.config import settings
    from mcp_searxng.logging import configure_logging
    configure_logging(settings.log_level, settings.log_format)

    if args.stdio:
        # Import for side-effect of @mcp.tool registrations
        from mcp_searxng.server import mcp
        mcp.run(transport="stdio")
        return

    # HTTP path (existing behavior)
    import uvicorn
    from mcp_searxng.server import build_app
    uvicorn.run(
        build_app(),
        host=settings.mcp_host,
        port=settings.mcp_port,
        log_level=settings.log_level.lower(),
    )
```

**Operational notes:**

1. **Stdio mode must not write logs to stdout.** MCP stdio uses stdout as the JSON-RPC channel. Anything non-protocol on stdout corrupts the framing. Configure the logger to write to **stderr** in stdio mode. The `structlog` + stdlib setup above already uses `StreamHandler()` which defaults to stderr — confirm this explicitly and add a test.

2. **`MCP_API_KEY` should still be *required* by `Settings`** even in stdio mode, because invocation is `python -m mcp_searxng --stdio` — the module imports `config.py` which imports `Settings()`, which demands the env var. Options:
   - Keep the requirement and document "set `MCP_API_KEY` to any value for stdio" in the README (simplest)
   - Or make `MCP_API_KEY` conditionally optional via a post-init validator (more correct but more code)

   Recommendation: **keep it required**, document the workaround. Simpler for the owner to reason about.

3. **`SEARXNG_BASE_URL` is still required** — that's unambiguous.

4. **Docker image can ship stdio-capable** by default — the same binary supports both modes. Operators who want stdio can `docker run -i ghcr.io/magnus919/mcp-searxng --stdio`. Document this in the README.

**What the SDK supports today (verified against the GitHub README and SDK docs):**

- `mcp.run()` with no argument defaults to stdio transport.
- `mcp.run(transport="streamable-http")` runs the full Streamable HTTP stack inline (not what this project wants — we use our own uvicorn call because we need `BearerAuthMiddleware`).
- `mcp.run(transport="sse")` runs the deprecated SSE transport. Do not use.
- Stdio transport support has been in the SDK since well before the `mcp[cli]>=1.2.0` floor used here. It is stable.

**What NOT to use:** Forking a separate process. Maintaining two FastMCP instances. Writing a custom stdio handler — the SDK already handles it.

**Fits into which layer:** Entry Point layer only (`__main__.py`). The module-level `mcp` instance in `server.py` is the same object serving both transports; no change to `server.py` tool registrations.

---

### 7. Reproducible Builds — **HIGH confidence**

**Recommendation:** Commit `uv.lock`, pin the Docker base image by SHA256 digest in addition to the tag, and use Dependabot to keep both current.

**Part A — `uv.lock`:**

- **Verified:** `uv.lock` is the current recommended lockfile format for uv projects. The official uv docs state explicitly: *"This file should be checked into version control, allowing for consistent and reproducible installations across machines."*
- **Format:** Universal / cross-platform — a single `uv.lock` captures resolutions for all supported Python markers (OS, arch, Python version). No separate lockfile per platform needed.
- **Generation:** `uv lock` (explicit) or implicitly by `uv sync`. Updates with `uv lock --upgrade` (all deps) or `uv lock --upgrade-package <name>` (targeted).
- **Dockerfile implication:** Use `uv sync --frozen` in the Docker build so the image is built against exactly `uv.lock`, not a fresh resolve. If `uv.lock` is out of date relative to `pyproject.toml`, the build fails loudly — that is the desired behavior.
- **pyproject.toml implication:** Keep the existing floors (`mcp[cli]>=1.2.0`, etc.) generous. Let `uv.lock` handle exact pinning. Do **not** add upper bounds.

**Part B — Docker base image digest pinning:**

Current `Dockerfile:2`:

```dockerfile
FROM python:3.12-slim
```

Recommended:

```dockerfile
FROM python:3.12-slim@sha256:<64-char-digest>
```

Retain the human-readable tag before the `@sha256:...` — both Dependabot and Renovate recognize this dual form and update the digest in place while keeping the tag for readability. This is the documented pattern in both tools' docs.

Get the current digest with:
```bash
docker pull python:3.12-slim
docker inspect --format='{{index .RepoDigests 0}}' python:3.12-slim
```

**Part C — Automated updates (Dependabot):**

Create `.github/dependabot.yml`:

```yaml
version: 2
updates:
  # Python package updates via uv
  - package-ecosystem: "uv"
    directory: "/"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 5

  # Docker base image digest updates
  - package-ecosystem: "docker"
    directory: "/"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 3

  # GitHub Actions version updates
  - package-ecosystem: "github-actions"
    directory: "/"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 3
```

Notes:

- **uv ecosystem support in Dependabot** landed in 2025. If it causes friction, fall back to `pip` ecosystem and read from `pyproject.toml` floors (less precise but still useful).
- **Docker ecosystem** updates the FROM-line digest when a new image is pushed under the same tag. This is exactly what digest pinning asks for.
- **GitHub Actions ecosystem** bumps the `@v6` pins when a new major ships. For major-version pins (`@v7`), Dependabot keeps them locked to the tag, which is the desired behavior — you only want a PR when v8 comes out, not for every minor bump.

**Alternative:** Renovate (via the Renovate GitHub App) offers richer controls (`docker:pinDigests` preset, grouping, automerge rules) but is another SaaS dependency. **Recommend Dependabot** for this project — native GitHub, zero setup, adequate for the update cadence a small Docker-wrapped project needs.

**What NOT to use:** Floating tags (`python:latest`, `python:3`), no lockfile at all, `pip freeze > requirements.txt` as a lockfile substitute (uv's resolver is the authoritative tool in this stack).

**Fits into which layer:** Project infrastructure — `Dockerfile`, `uv.lock`, `.github/dependabot.yml`. No code changes.

---

## Optional Extras — Not Required for v1, Worth Flagging

### `hishel` for `list_engines` / `/config` caching — **MEDIUM confidence, LOW priority**

The medium-severity concern in `.planning/codebase/CONCERNS.md` about caching upstream `/config` can be addressed with `hishel>=1.1` — an RFC 9111 HTTP caching library that plugs into httpx as a transport. It would give `list_engines` a configurable TTL cache with near-zero code.

**Simpler alternative for v1:** A tiny in-process cache (`functools.lru_cache` with TTL via `async_lru` or a hand-rolled 30-line async TTL dict) keyed on "config" with a 5-minute default. No new dependency, trivially testable. Prefer this unless the HTTP-caching semantics of hishel (Cache-Control header respect, revalidation) are specifically valued.

**Recommendation:** Defer to a later milestone. Not on the v1 critical path.

### `asgi-correlation-id` for `X-Request-ID` — **LOW confidence, LOW priority**

Provides a drop-in middleware that reads/generates `X-Request-ID` on every request and binds it to structlog's contextvars. Clean integration but adds a dependency for what is effectively 15 lines of custom middleware. Skip for v1 unless the correlation-ID header is an explicit requirement.

---

## Installation

All versions below are floors, not pins. Exact versions are resolved into `uv.lock`.

```bash
# Runtime additions to [project.dependencies] in pyproject.toml
uv add structlog stamina slowapi

# Test additions to [project.optional-dependencies.dev]
uv add --dev pytest pytest-asyncio respx

# After either add, commit uv.lock
git add pyproject.toml uv.lock
```

Resulting `pyproject.toml` sections (merged with existing):

```toml
[project]
dependencies = [
    "mcp[cli]>=1.2.0",
    "starlette>=0.37",
    "httpx>=0.27",
    "pydantic>=2.7",
    "pydantic-settings>=2.3",
    "uvicorn>=0.30",
    # --- v1 additions ---
    "structlog>=25.4",
    "stamina>=25.2",
    "slowapi>=0.1.9",
]

[project.optional-dependencies]
dev = [
    "ruff>=0.6",
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "respx>=0.22",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

---

## Alternatives Considered

| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| `stamina` | raw `tenacity` | If you need non-default retry policies that stamina deliberately hides (e.g. custom wait functions per exception type). Not this project. |
| `stamina` | `httpx.HTTPTransport(retries=N)` | **Complement, not replacement.** Set `retries=2` on the transport for cheap connect-retry *in addition to* stamina. |
| `structlog` | stdlib + `python-json-logger` | If you refuse to add an abstraction over stdlib logging. Valid but noisier per-call. |
| `respx` | `pytest-httpx` | If you prefer fixture-style mocking over decorator/context-manager style. Roughly equivalent; respx has the bigger community. |
| `slowapi` | Reverse-proxy rate limiting (Caddy/Nginx) | If operators are already running a reverse proxy, skip the in-process limit and document the proxy-level config. Out of scope for v1 defaults. |
| `slowapi` | `limits` (raw) | Only if you want to hand-roll Starlette integration. slowapi is built on top of `limits`. |
| Dependabot (digest updates) | Renovate | If you need grouping rules, automerge, or cross-repo presets. Otherwise Dependabot is the boring GitHub-native choice. |
| `docker/build-push-action@v7` | Native arm64 GitHub runner matrix | When arm64 QEMU build time becomes a release-blocker. Free-tier arm64 runners are available in 2025-2026 but add workflow complexity. |

---

## What NOT to Use

| Avoid | Why | Use Instead |
|-------|-----|-------------|
| `loguru` | Monkey-patches stdlib logging globally, fights with uvicorn's own logger config. | `structlog` with `ProcessorFormatter`. |
| `requests` / `requests-mock` | Sync-only. This codebase is async-first; wrong library. | `httpx.AsyncClient` (already present) + `respx`. |
| `aioresponses` | Targets `aiohttp`, not httpx. | `respx`. |
| `backoff` | Older, less active than stamina. | `stamina`. |
| `retrying` | Unmaintained since ~2016. | `stamina`. |
| Raw `while True:` retry loops | No jitter, no cap, easy to get wrong. | `stamina`. |
| `fastapi-limiter` | FastAPI-specific, Redis-mandatory. | `slowapi`. |
| `python:3.12-slim` unpinned tag | Floats over time; destroys reproducibility. | `python:3.12-slim@sha256:<digest>`. |
| `pip freeze > requirements.txt` as lockfile | uv's resolver is the authoritative tool in this stack. | Commit `uv.lock`. |
| FastMCP SSE transport (`mcp.run(transport="sse")`) | Deprecated by the 2025-03-26 MCP spec. | Streamable HTTP (already in use) + stdio (new entry point). |
| A second `FastMCP` instance for stdio | Tool registrations would diverge between transports. | Single module-level `mcp` instance, `mcp.run(transport="stdio")` when the `--stdio` flag is set. |

---

## Stack Patterns by Variant

**If the deployment is single-container LAN (the default):**
- Use in-memory rate limiting (`slowapi` default storage).
- Use the `requests_per_minute` value from a single env var — no per-user quotas.
- Skip `asgi-correlation-id` — one container, one log stream, `request.url.path` + timestamp is enough.

**If the deployment is ever put behind a reverse proxy:**
- Document `X-Forwarded-For` configuration in the README (slowapi's key func reads `request.client.host`, which becomes `127.0.0.1` if the proxy doesn't forward the real client IP).
- Consider Redis-backed `slowapi` if rate limits must survive container restarts (`slowapi` + `redis-py`).

**If stdio is the primary transport for a particular user:**
- They run `docker run -i ghcr.io/magnus919/mcp-searxng --stdio` or point their stdio-only client at `python -m mcp_searxng --stdio`.
- `MCP_API_KEY` is still required by `Settings` — document the workaround ("set to any value, it is unused in stdio mode").
- Logs must go to stderr (confirmed behavior of `StreamHandler()` — add a test).

---

## Version Compatibility

| Package | Compatible With | Notes |
|---------|-----------------|-------|
| `structlog>=25.4` | `python>=3.9` | No known conflicts with uvicorn or Starlette. |
| `stamina>=25.2` | `python>=3.10`, `tenacity` (bundled transitively) | No direct tenacity version pin needed. |
| `slowapi>=0.1.9` | `starlette>=0.37`, `limits` | Transitive `limits` library pulls in `Deprecated`; harmless. |
| `respx>=0.22` | `httpx>=0.25` | Current project is `httpx>=0.27` — compatible. |
| `pytest-asyncio>=0.24` | `pytest>=8.2` | `asyncio_mode="auto"` has been stable since 0.21. |
| `mcp[cli]>=1.2.0` (existing) | Streamable HTTP transport, `FastMCP.run(transport="stdio")` | Stdio support is stable at this floor. Latest SDK is 1.27.0 (April 2026). |
| `uv.lock` | `uv>=0.4` recommended | Lockfile format stable as of 2025. |
| `docker/metadata-action@v6` | `docker/build-push-action@v7` | Shipped together, tested together. |
| `astral-sh/setup-uv@v8` | `uv.lock` caching | Reads `uv.lock` hash to key the cache; no extra config. |

---

## Confidence Summary

| Dimension | Confidence | Why |
|-----------|------------|-----|
| Testing (pytest + pytest-asyncio + respx + ASGITransport) | HIGH | Exact pattern already recommended in `.planning/codebase/TESTING.md`; verified library versions on PyPI. |
| Rate limiting (`slowapi`) | MEDIUM | slowapi's slow release cadence and Starlette-vs-FastAPI integration patterns deserve a spike before merge. Library itself is stable and widely used. |
| Retries (`stamina`) | HIGH | Verified library purpose, version, async support, httpx integration pattern on the official GitHub repo. Clean fit for a non-specialist owner. |
| Structured logging (`structlog`) | HIGH | Verified ProcessorFormatter pattern against official docs; known to integrate with uvicorn. |
| Release tooling (GitHub Actions + `docker/*`) | HIGH | All action versions verified on GitHub Marketplace as of April 2026. Documented happy path. |
| Stdio transport | HIGH | Verified `mcp.run(transport="stdio")` pattern against MCP SDK README. Shared-instance pattern is the SDK's own recommendation. |
| Reproducible builds (`uv.lock` + digest pin + Dependabot) | HIGH | Verified against official uv docs and Dependabot docs. |

**Overall:** HIGH. The only MEDIUM is slowapi, and that's about integration ergonomics, not capability.

---

## Sources

### Official Documentation (verified April 2026)

- [MCP Python SDK — GitHub](https://github.com/modelcontextprotocol/python-sdk) — `FastMCP.run(transport=...)` signature, stdio default, shared tool-registration pattern. HIGH.
- [uv Project Layout Docs](https://docs.astral.sh/uv/concepts/projects/layout/) — `uv.lock` is recommended, commit to VCS, universal cross-platform lockfile. HIGH.
- [HTTPX Transports — Official Docs](https://www.python-httpx.org/advanced/transports/) — `HTTPTransport(retries=N)` only retries `ConnectError`/`ConnectTimeout`; docs explicitly recommend a general-purpose library (tenacity) for other retry behaviors. HIGH.
- [structlog standard-library integration docs](https://github.com/hynek/structlog/blob/main/docs/standard-library.md) — `ProcessorFormatter.wrap_for_formatter` + `foreign_pre_chain` pattern for uvicorn JSON unification. HIGH.
- [stamina GitHub README](https://github.com/hynek/stamina) — opinionated tenacity wrapper, async support, httpx integration example, production-grade status. HIGH.
- [slowapi GitHub](https://github.com/laurentS/slowapi) and [slowapi docs index](https://github.com/laurentS/slowapi/blob/master/docs/index.md) — Starlette support, decorator-based, `Limiter` + exception handler pattern. MEDIUM (docs less polished than the other libraries in this list).
- [python-json-logger GitHub (nhairs fork)](https://github.com/nhairs/python-json-logger) — confirmed active maintenance under new ownership, v4.1.0 (March 2026). HIGH for maintenance status; not the recommended choice but verified alive.

### PyPI Version Verification (April 2026)

- [pytest on PyPI](https://pypi.org/pypi/pytest/json) — latest 9.0.3. Floor `>=8.3` chosen as a safer generic floor.
- [pytest-asyncio on PyPI](https://pypi.org/pypi/pytest-asyncio/json) — latest 1.1.0 (July 2025). Floor `>=0.24` for `asyncio_mode="auto"` support.
- [respx on PyPI](https://pypi.org/pypi/respx/json) — latest 0.23.1 (April 2026). Requires `httpx>=0.25`; project is already on `httpx>=0.27`.
- [stamina on PyPI](https://pypi.org/pypi/stamina/json) — latest 25.2.0 (December 2025). Python `>=3.10`.
- [structlog on PyPI](https://pypi.org/pypi/structlog/json) — latest 25.5.0 (October 2025).
- [slowapi on PyPI](https://pypi.org/pypi/slowapi/json) — latest 0.1.9 (February 2024). Slow release cadence but stable.
- [hishel on PyPI](https://pypi.org/pypi/hishel/json) — latest 1.1.9. Flagged as optional extra, not v1 requirement.
- [tenacity on PyPI](https://pypi.org/pypi/tenacity/json) — latest 9.1.4 (February 2026). Pulled in transitively by stamina.
- [asgi-correlation-id on PyPI](https://pypi.org/pypi/asgi-correlation-id/json) — latest 4.3.4 (October 2024). Flagged as optional extra.
- [mcp on PyPI](https://pypi.org/pypi/mcp/json) — latest 1.27.0 (April 2026). Existing `>=1.2.0` floor stays.
- [uvicorn on PyPI](https://pypi.org/pypi/uvicorn/json) — latest 0.44.0. Existing `>=0.30` floor stays.

### GitHub Actions Marketplace (verified April 2026)

- [docker/metadata-action v6](https://github.com/marketplace/actions/docker-metadata-action) — current major `@v6`. HIGH.
- [docker/build-push-action v7](https://github.com/marketplace/actions/build-and-push-docker-images) — current major `@v7`, tag v7.0.0. HIGH.
- [docker/setup-buildx-action v4](https://github.com/marketplace/actions/docker-setup-buildx) — current major `@v4`, tag v4.0.0. HIGH.
- [docker/login-action v4](https://github.com/marketplace/actions/docker-login) — current major `@v4`. HIGH.
- [docker/setup-qemu-action v4](https://github.com/marketplace/actions/docker-setup-qemu) — current major `@v4`, tag v4.0.0. HIGH.
- [astral-sh/setup-uv](https://github.com/astral-sh/setup-uv) — latest v8.0.0. HIGH.

### Supplementary WebSearch findings (verified against primary sources)

- Renovate and Dependabot both recognize the `FROM python:3.12-slim@sha256:<digest>` dual-form pinning pattern. ([Renovate Docker docs](https://docs.renovatebot.com/docker/), Dependabot issue tracker). HIGH.
- Uvicorn access logs route through stdlib logging and can be unified with structlog via `ProcessorFormatter` + setting `propagate=True` on `uvicorn.access`. ([structured-logging gist for FastAPI/Uvicorn/Structlog/Datadog](https://gist.github.com/nymous/f138c7f06062b7c43c060bf03759c29e)). HIGH.
- `httpx.ASGITransport` is the in-process ASGI test pattern for async tests; Starlette's own `TestClient` is sync-only and less idiomatic for an async-first codebase. ([Starlette TestClient docs](https://www.starlette.io/testclient/), [HTTPX Transports](https://www.python-httpx.org/advanced/transports/)). HIGH.

---

## Layer Mapping — Where Each Recommendation Lives

| Recommendation | Existing Layer | File(s) Affected |
|---------------|----------------|------------------|
| `structlog` configuration | Entry Point Layer | `src/mcp_searxng/__main__.py` (new `configure_logging()`); optional new `src/mcp_searxng/logging.py` |
| Request-context logging middleware | Transport/Auth Layer | `src/mcp_searxng/server.py` (new middleware or extension of `BearerAuthMiddleware`) |
| `stamina.retry` wrapper + granular `httpx.Timeout` | Client Layer | `src/mcp_searxng/searxng_client.py` |
| `slowapi` Limiter | Transport/Auth Layer | `src/mcp_searxng/server.py` (instantiate `Limiter`, register handler in `build_app()`, decorate tool path) |
| `--stdio` entry point | Entry Point Layer | `src/mcp_searxng/__main__.py` (argparse + branch) |
| Input hardening (`max_length` on `query`, `language` regex) | Tool/MCP Layer | `src/mcp_searxng/server.py` (tool function signatures) |
| Lifespan + `SearXNGClient.aclose()` | Transport/Auth Layer | `src/mcp_searxng/server.py` (`build_app()` lifespan handler) |
| `pytest` / `pytest-asyncio` / `respx` tests | New `tests/` directory | `tests/test_auth_middleware.py`, `tests/test_searxng_client.py`, `tests/test_search_tool.py`, `tests/conftest.py`, etc. |
| `uv.lock` | Project root | `uv.lock` (new, committed) |
| Dockerfile digest pin | Project root | `Dockerfile` |
| `.dockerignore` | Project root | `.dockerignore` (new) |
| `dependabot.yml` | Project infra | `.github/dependabot.yml` (new) |
| CI workflow | Project infra | `.github/workflows/ci.yml` (new) |
| Release workflow | Project infra | `.github/workflows/release.yml` (new) |

---

*Stack research for: production hardening of a Python FastMCP + Streamable HTTP server*
*Researched: 2026-04-09*
