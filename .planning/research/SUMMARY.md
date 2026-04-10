# Project Research Summary: mcp-searxng

**Project:** mcp-searxng
**Domain:** Brownfield production-hardening of a Python FastMCP + Streamable HTTP server wrapping SearXNG, intended for public OSS publication on GHCR
**Researched:** 2026-04-09
**Confidence:** HIGH

**Research files synthesized (all at `.planning/research/`):**
- STACK.md
- FEATURES.md
- ARCHITECTURE.md
- PITFALLS.md
- PROJECT.md (scope anchor at `.planning/PROJECT.md`)

---

## TL;DR — Decisions the User Needs to Make Before Anything Else

Two of these block further planning. None require implementation work, but all need a written answer before the roadmapper commits phases to paper.

1. **Name collision — DECIDE BEFORE v0.1.0 TAG.** `mcp-searxng` is already taken by `ihor-sokoliuk/mcp-searxng` (TypeScript, Docker Hub, published Dec 2024). `mcp-searxng` is also taken on PyPI by a *third* project. Options: **(a) keep the name**, never publish to PyPI, add a prominent "Not affiliated with" note in the README; or **(b) rename** to something distinctive (`mcp-searxng-py`, `searxng-mcp-server`, `magnus-mcp-searxng`). The GHCR path `ghcr.io/magnus919/mcp-searxng` is safe because GHCR namespaces under the user, but discoverability is hobbled. **This is the single most important decision in this milestone.** See PITFALLS.md §10.

2. **Transport architecture — `stateless_http=True, json_response=True` vs. session-based.** Switching to stateless/json-response sidesteps three serious bugs at once: the `BaseHTTPMiddleware` streaming memory bug, the MCP SDK lifespan-on-startup bug (`#1300`), and the stateless-lifespan-per-request bug (`#1304`). Trade-off: some MCP clients expect SSE framing. Recommendation: **default to stateless+json**, add `MCP_STATELESS` / `MCP_JSON_RESPONSE` env overrides, verify against MCP Inspector + Claude Code + Cline + one SSE-requiring client before tag. See PITFALLS.md §12.

3. **FEATURES milestone is tiny — confirm the narrow scope.** The "complete `/search` parameter coverage" milestone is **three changes, all in `server.py`**, verified against upstream source: add `"week"` to the `time_range` `Literal` (bug fix), add `timeout_limit: float | None = None` parameter (new), update docstring to add the `query` response key and document inline `!!bang` / `:lang` / `<N` syntax. Everything else a consumer might expect (`autocomplete`, `image_proxy`, `enabled_plugins`, etc.) is verified to have zero effect on the JSON response and is explicitly out of scope. **Confirm this is acceptable** — the milestone could read as "disappointingly small" until you see the negative-scope evidence. See FEATURES.md §MVP Definition.

4. **Retry/timeout total budget vs. MCP client timeout.** Client tool-call timeouts (Claude Desktop ~60s) can be blown past by a naïve retry + 30s read timeout = 90s worst case. The hardening phase needs an explicit total-time budget (`asyncio.wait_for` ~30-45s) wrapping the retry+search flow, with per-attempt timeouts tuned well below it. See PITFALLS.md §15.

5. **Lifespan wiring strategy.** Two legitimate options exist for `SearXNGClient.aclose()` on shutdown: (a) mutate `inner.router.lifespan_context` to compose with FastMCP's session-manager lifespan (pragmatic, ~8 lines, documented Starlette attribute but not a public stability guarantee), or (b) wire shutdown at the uvicorn level (`server.serve(); finally: client.aclose()`) bypassing the FastMCP lifespan story entirely (sidesteps SDK bugs `#1300`/`#1304`). Pick one and document the choice. See ARCHITECTURE.md §3.2 and PITFALLS.md §3.

---

## Executive Summary

**mcp-searxng** is a brownfield single-commit Python MCP server that already works — four intentionally thin files wrapping SearXNG over Streamable HTTP with bearer-token auth and a Docker Compose deployment. The v1 milestone is NOT a rewrite; it is **production hardening before public GHCR publication**: tests, CI, retries, structured logging, rate limiting, graceful shutdown, stdio transport, a bundled SearXNG compose, and reproducible builds. The four-file layout, the `BearerAuthMiddleware` design, and the `build_app()` seam all stay in place. Every new concern slots in additively.

The research converges on three cross-cutting risks that a first-time OSS publisher won't see without reading the MCP spec, the Starlette issue tracker, the MCP Python SDK issue tracker, and the SearXNG bot-detection docs. First, the MCP spec **MUSTs Origin-header validation** to prevent DNS rebinding against LAN deployments — the current middleware doesn't do this, and the SDK doesn't enforce it for you. Second, `BaseHTTPMiddleware` is being deprecated and has documented streaming/background-task/contextvar bugs that bite exactly the Streamable HTTP code path; rewriting `BearerAuthMiddleware` as pure ASGI costs ~30 lines and fixes multiple future problems at once. Third, the bundled SearXNG compose is *more dangerous than the current single-container shape*: SearXNG disables JSON format by default, refuses to start with the default `ultrasecretkey`, and ships a bot-detection limiter that classifies `User-Agent: python-httpx` as abusive. All three must be pre-configured in a shipped `settings.yml` or the zero-config user experience is broken on first run.

The feature work itself ("complete the search tool") is **surgical and nearly empty** — three changes in `server.py`, all of which are either a one-line `Literal` fix or a docstring update. The research verified against upstream `searxng/searxng` source that nothing consequential is hiding in `/search` parameters we don't already expose. The weight of v1 is hardening, not features, and the roadmap should reflect that ratio.

---

## Key Findings

### Recommended Stack

All new libraries below are **gap-fillers on top of the existing stack** (Python 3.12, `mcp[cli]>=1.2.0` FastMCP, Starlette, httpx, pydantic-settings, uvicorn, ruff, Docker Compose). No framework swaps, no rewrites. The owner is a Docker/Linux operator, not a career Python engineer — boring-and-documented wins over clever everywhere.

**Runtime additions** (go into `[project.dependencies]`):

| Package | Floor | Purpose |
|---------|-------|---------|
| `stamina` (wraps `tenacity`) | `>=25.2` | Upstream retry wrapper with sane defaults: exponential backoff + jitter, bounded attempts, bounded total time. hynek's opinionated wrapper; dramatically safer than raw tenacity for a non-specialist. Applied inside `SearXNGClient.search()` / `.config()` / `.probe()`. |
| `structlog` | `>=25.4` | JSON + console logging behind one `LOG_FORMAT=json\|text` env flag. `ProcessorFormatter` unifies uvicorn access logs, httpx logs, and app logs through a single renderer. Contextvars carry per-request `request_id`/`client_ip`/`duration_ms`/`tool_name` fields. |
| `slowapi` | `>=0.1.9` | Per-IP rate limit on `/mcp`, in-memory backend, Starlette-native, decorator-based so `/healthz` and `/readyz` stay unrate-limited automatically. **MEDIUM confidence** — slowapi's release cadence is slow; spike the FastMCP integration before committing. |

**Dev additions** (go into `[project.optional-dependencies].dev`):

| Package | Floor | Purpose |
|---------|-------|---------|
| `pytest` | `>=8.3` | Test runner. |
| `pytest-asyncio` | `>=0.24` | `asyncio_mode="auto"` — every `async def test_*` is automatically async. Function-scoped event loops to avoid httpx client leakage (Pitfall 8). |
| `respx` | `>=0.22` | Mock upstream SearXNG at the httpx transport layer. Use **route-based matching**, not `params=` matching — respx's param semantics are a known trap. |

**Testing pattern** (zero-network, in-process):

```python
transport = httpx.ASGITransport(app=build_app())
async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
    ...  # exercises the full middleware stack without a bound port
```

**Release tooling** (GitHub Actions, all major versions verified on Marketplace April 2026):

- `actions/checkout@v4`, `astral-sh/setup-uv@v8`, `docker/setup-buildx-action@v4`, `docker/login-action@v4`, `docker/metadata-action@v6`, `docker/build-push-action@v7`.
- **NOT QEMU for arm64.** GitHub's free `ubuntu-24.04-arm` runners went GA for public repos in August 2025. Use a native matrix build (amd64 on `ubuntu-24.04`, arm64 on `ubuntu-24.04-arm`) + a `merge` job that stitches per-arch digests into a multi-arch manifest. QEMU builds on Python wheels are 10-30x slower and regularly hit the 6-hour job timeout. See PITFALLS.md §9.
- Two workflows: `ci.yml` (lint + test + docker build smoke on every PR and push-to-main) and `release.yml` (multi-arch build + push to GHCR on `v*` tag push only). Tag-only publishing sidesteps Dependabot permission weirdness.

**Reproducible builds:**

- Commit `uv.lock`; Dockerfile uses `uv sync --frozen --no-dev --compile-bytecode`.
- Pin Docker base image with `FROM python:3.12-slim-bookworm@sha256:<digest>` (dual-form recognized by Dependabot).
- Set `ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy`.
- Multi-stage build: `chown -R mcp:mcp /app/.venv` after COPY to fix non-root permission issues.
- `.github/dependabot.yml` for `uv`, `docker`, and `github-actions` ecosystems.

**What NOT to use:** `loguru` (monkey-patches stdlib), `requests`/`requests-mock` (sync-only), `backoff`/`retrying` (stale), `fastapi-limiter` (wrong framework), Alpine base image (musl vs. manylinux wheels), `BaseHTTPMiddleware` (being deprecated — see below).

See STACK.md for full rationale, version verification, layer mapping, and alternatives considered.

### Expected Features

The FEATURES milestone is small and the rationale is in the negative space — most of what a "complete wrapper" seems like it should have is verified to have zero effect on the JSON response. Sources confirmed against current `searxng/searxng` master branch (`webadapter.py`, `webutils.py`, `preferences.py`, `query.py`), not training data.

**Must have (three changes, all in `server.py`, no client-layer changes):**

1. **Fix `time_range` `Literal` to include `"week"`** — upstream accepts `day/week/month/year`; current `Literal["day", "month", "year"]` silently rejects `"week"`. One-line change. Bug-fix dressed up as a feature.
2. **Add `timeout_limit: float | None = None`** parameter — per-query upstream engine-fanout timeout. Real value: lets agents cap upstream latency per call. Distinct from the httpx client read timeout. The existing client's generic `**params` handler already None-drops, so no `searxng_client.py` change is required.
3. **Update the `search` docstring** to (a) add `query` to the documented response keys (the upstream `get_json_response` emits 8 top-level keys; current docstring lists 7), (b) mention `!!bang` external-bang syntax alongside `!bang`, (c) mention `:lang` inline language override, (d) mention the `<N` inline timeout syntax alongside the new `timeout_limit` parameter.

**Should have (differentiators):**

- None specific to this milestone. `timeout_limit` is mildly differentiating (no popular SearXNG client library — `langchain_community`, `litellm`, n8n — exposes it), but that's a by-product of correctness, not a designed feature.

**Defer / explicitly out of scope (verified against upstream source to confirm they're not hiding effects):**

- `autocomplete` — only affects the separate `/autocomplete` endpoint, zero effect on `/search` JSON.
- `image_proxy` — only affects HTML template rendering, not `img_src` in JSON.
- `enabled_plugins` / `disabled_plugins` / `enabled_engines` / `disabled_engines` — preference-cookie keys, operator-level config, zero per-request effect.
- `theme`, `locale`, `method`, `results_on_new_tab`, `url_formatting`, etc. — UI-only preference keys.
- `external_bang` as a dedicated parameter — redundant with inline `!!bang` in `q`.
- `engine_data-<eng>-<key>` — niche cursor-paging state, no sensible MCP signature.
- `preferences` encoded blob — session/cookie mechanism, wrong fit for stateless MCP.
- Any new MCP tool (autocomplete tool, stats tool, image_proxy tool) — PROJECT.md scoping decision, reconfirmed against `/search` params to confirm nothing is hiding.

**Negative test assertions (guardrails for the testing milestone):** explicit tests that `enabled_plugins`, `autocomplete`, `image_proxy`, `theme` are **not** accepted parameters on the `search` tool, so a future well-meaning contributor can't re-open the scope.

See FEATURES.md for the full enumerated gap list, anti-feature rationale, and competitor matrix.

### Architecture Approach

**The four-file layout stays.** Every new concern lands additively in one of `config.py`, `searxng_client.py`, `server.py`, or `__main__.py`. No subpackages. One new sibling is acceptable if the `server.py` file balloons (e.g., a new `logging.py` for `configure_logging()`), but likely none are needed. Tool registrations remain module-level and import-time, shared between HTTP and stdio transports via the single `mcp` singleton.

**Major components (additive):**

1. **`__main__.py`** — adds `argparse` for `--stdio` vs HTTP. HTTP path calls `configure_logging() → build_app() → uvicorn.run(..., log_config=None)`. stdio path calls `configure_logging() → anyio.run(run_stdio)`. The `log_config=None` is critical — uvicorn's default dictConfig clobbers our log handlers.
2. **`server.py` `_lifespan_cm` async contextmanager** — opens `SearXNGClient` on startup, closes on shutdown. Shared by both transports. HTTP path composes with FastMCP's hardcoded session-manager lifespan by mutating `inner.router.lifespan_context`; stdio path wraps `mcp.run_stdio_async()` directly.
3. **`server.py` new middleware stack** — three pure-ASGI middleware (rewritten from `BaseHTTPMiddleware` — see Pitfalls):
   - `RateLimitMiddleware` (outermost, bypasses `/healthz` and `/readyz`),
   - `RequestLogMiddleware` (middle; captures final status including 401s emitted by auth),
   - `BearerAuthMiddleware` (innermost; also adds Origin-header validation and case-insensitive scheme parsing — see Pitfalls).
   **Critical ordering rule (verified against Starlette source):** in Starlette, the LAST `add_middleware()` call is the FIRST middleware executed. Add innermost-to-outermost, with a big comment explaining why.
4. **`server.py` `/readyz` custom route** — `@mcp.custom_route("/readyz", methods=["GET"])`, **authenticated** (no bypass — `/readyz` does real work and becomes a DoS amplifier if unauthenticated; `/healthz` keeps its unauthenticated bypass for orchestrator liveness). Calls a new `SearXNGClient.probe()` with its own short timeout, NOT sharing the retry budget.
5. **`searxng_client.py` retry + granular timeouts** — `httpx.Timeout(connect=5, read=15, write=5, pool=5)` (reduced from the current flat 30s — see Pitfall 15), plus `tenacity.AsyncRetrying` (or stamina wrapper) with `retry_if_exception((ConnectError, ReadTimeout, RemoteProtocolError))` + status-code check for 502/503/504. Wraps total flow in `asyncio.wait_for(..., timeout=SEARXNG_TOTAL_BUDGET)` to bound cumulative wall time below the MCP client's tool-call timeout.
6. **`config.py` new fields** — `LOG_FORMAT`, `MCP_ALLOWED_ORIGINS`, `RATE_LIMIT_PER_MINUTE`, `SEARXNG_CONNECT_TIMEOUT`, `SEARXNG_TOTAL_BUDGET`, `SEARXNG_MAX_RETRIES`, `MCP_PROXY_HEADERS`, `MCP_FORWARDED_ALLOW_IPS`. Change `MCP_HOST` default from `0.0.0.0` to `127.0.0.1` (Docker Compose overrides via env).
7. **Bundled `docker-compose.yml`** — adds a `searxng` service on an internal bridge network (NOT host-published), `depends_on: condition: service_healthy`, bind-mounts a shipped `./searxng/settings.yml` with `formats: [html, json]` + `limiter: false` + `public_instance: false` + `secret_key: "${SEARXNG_SECRET_KEY}"`. Ships a `docker-compose.override.yml.example` for users with their own upstream.

**Build order** (each step assumes the previous lands; cross-cutting tests ride alongside each step):

1. Structured logging + `log_config=None` (unblocks all audit/retry logging) + fix latent `basicConfig` no-op bug.
2. Lifespan composer + `client.aclose()` wiring (required before client retry refactor).
3. Granular httpx timeouts + retries in `SearXNGClient` + total-time budget.
4. `RequestLogMiddleware` + demote raw query to DEBUG.
5. `/readyz` custom route + `SearXNGClient.probe()`.
6. `RateLimitMiddleware` + `slowapi` dep.
7. Structured auth-failure logging inside `BearerAuthMiddleware` (tiny; piggybacks on (1)).
8. **Pure-ASGI middleware rewrite** (Pitfall 2) + Origin-header validation (Pitfall 1) + case-insensitive bearer scheme (Pitfall 4) — consolidated into one refactor.
9. stdio transport entry point (+ stdout redirection guard, Pitfall 13).
10. Bundled `docker-compose.yml` + shipped `./searxng/settings.yml` + `SEARXNG_SECRET_KEY` generation docs.
11. Reproducible builds (`uv.lock` + digest pin + `.dockerignore` + Dependabot).
12. CI + release workflows (`ci.yml`, `release.yml` with native arm64 matrix).
13. OSS hygiene (README threat model, CHANGELOG, SECURITY.md, SPDX headers).

See ARCHITECTURE.md for full middleware-ordering proofs against Starlette source, the `_LifespanComposer` ASGI alternative if `router.lifespan_context` mutation proves fragile, end-to-end request flow, and anti-patterns.

### Critical Pitfalls (Top 5)

All five are non-obvious, not in the existing `.planning/codebase/CONCERNS.md`, and verified against primary sources (MCP spec text, SDK issue trackers, SearXNG source, Starlette source). Full details + prevention strategies in PITFALLS.md.

1. **MCP spec MUSTs Origin-header validation; current middleware doesn't do it** — DNS rebinding from a public website targets LAN-hosted MCP servers; bearer auth does not save you. The SDK doesn't enforce this for you. **Fix:** `MCP_ALLOWED_ORIGINS` env var + Origin check in middleware (403 on mismatch, allow if Origin absent). Default `MCP_HOST=127.0.0.1` (Docker Compose overrides). See PITFALLS.md §1 + §11.

2. **`BaseHTTPMiddleware` is being deprecated and has known bug classes that compound with Streamable HTTP** — unbounded streaming-response queue (OOM on slow clients), cancelled background tasks, swallowed exceptions, broken contextvars. The current `BearerAuthMiddleware` uses it. **Fix:** rewrite as pure ASGI middleware (`async def __call__(self, scope, receive, send)`) — ~30 lines, fixes all four bug classes at once, and simultaneously enables cleaner Origin validation + case-insensitive bearer parsing. See PITFALLS.md §2.

3. **MCP Python SDK has two known lifespan bugs affecting graceful shutdown** (`modelcontextprotocol/python-sdk#1300` — lifespan doesn't execute on startup for streamable-http; `#1304` — `stateless_http=True` makes lifespan enter/exit on every request). Planned `SearXNGClient.aclose()` on shutdown is exactly what these bugs break. **Fix:** either mutate `inner.router.lifespan_context` to compose with FastMCP's session-manager lifespan (pragmatic), or bypass FastMCP lifespan entirely by wrapping `uvicorn.Server.serve()` with a try/finally that calls `client.aclose()`. **Pin `mcp[cli]` to a version you've actually tested** and add an integration test that observes startup hooks firing before the first request. See PITFALLS.md §3.

4. **SearXNG's bundled compose will ship broken out of the box for three independent reasons:** (a) JSON format is disabled by default (`settings.yml` default is `formats: [html]`; calling `/search?format=json` returns 403), (b) SearXNG refuses to start with the default `secret_key: ultrasecretkey` (intentional tripwire), (c) SearXNG's built-in limiter classifies `User-Agent: python-httpx` as bot traffic and rate-limits the MCP server itself. **Fix:** ship a `./searxng/settings.yml` with `formats: [html, json]` + `limiter: false` + `public_instance: false` + `secret_key: "${SEARXNG_SECRET_KEY}"`, add `SEARXNG_SECRET_KEY` to `.env.example` with generation instructions, bind-mount the settings file in compose, add a CI smoke test (`docker compose up -d` → poll readiness → `curl` the JSON endpoint → assert 200). See PITFALLS.md §5, §6, §7.

5. **`httpx.AsyncClient` constructed at module import time leaks across pytest-asyncio's function-scoped event loops** — first test binds the client to its loop, second test's loop fails with `RuntimeError: Event loop is closed`. Tests pass in isolation, fail in full suite. Well-documented httpx footgun (`encode/httpx#2058`, `#2489`, `#2959`, `#3163`). **Fix:** separate "create" from "use" — `client: SearXNGClient | None = None` at module scope, `init_client(settings)` helper called by `build_app()` and pytest fixtures. Never `importlib.reload(server)`. Function-scoped fixtures. See PITFALLS.md §8.

**Also worth flagging (top-of-the-second-tier):** name collision on `mcp-searxng` (§10 — decision blocker before v0.1.0 tag), stdio transport stdout pollution (§13 — the #1 MCP server bug in 2025), retries blowing past client tool-call timeout without a total budget (§15), `follow_redirects=True` + basic auth leaking credentials on cross-host redirect (§25).

See PITFALLS.md for all 33 pitfalls, the pitfall-to-phase mapping, recovery strategies, and the "Looks Done But Isn't" release checklist.

---

## Implications for Roadmap

The research converges on **a small FEATURES milestone + a large hardening sequence + a publishing/release sequence**. Phases below are ordered by dependency, not by chronology — the roadmapper should preserve this ordering.

### Phase 1: Testability Refactor + First Tests

**Rationale:** everything downstream depends on a working test suite, and the test suite is blocked by module-level side effects (Pitfalls 8, 19, 22). This phase comes first because you can't safely refactor the middleware, the client, or the lifespan without tests, and you can't write tests against the current module-level `client = SearXNGClient(settings)` pattern.

**Delivers:**
- `tests/conftest.py` that sets env vars before test collection.
- `server.py` refactored so `client` is module-scoped-but-`None`-by-default, initialized by a `init_client(settings)` helper called from `build_app()` and fixtures.
- `httpx.ASGITransport` + `respx` fixture pattern established.
- First real tests: `BearerAuthMiddleware` auth bypass/reject paths, `/healthz` short-circuit, `SearXNGClient.search()` happy path via respx.
- Negative guardrail tests: `enabled_plugins`, `autocomplete`, `image_proxy` are NOT accepted parameters.

**Stack:** `pytest>=8.3`, `pytest-asyncio>=0.24` (auto mode, function-scoped loops), `respx>=0.22`.

**Avoids:** Pitfalls 8, 19, 22 — the whole cluster of test-isolation traps.

### Phase 2: Structured Logging Foundation

**Rationale:** ship before any other concern emits logs, so audit/retry/rate-limit logs are parseable from day one. Also fixes a latent `basicConfig` no-op bug in `__main__.py` that FastMCP's import-time `configure_logging` masks today.

**Delivers:**
- `configure_logging(settings)` helper in `server.py`, called from `__main__.main()` before `build_app()`.
- `LOG_FORMAT=json|text` env var honored (JSON for prod, console for dev).
- Unified formatter across `mcp_searxng`, `uvicorn`, `uvicorn.access`, `httpx`, `mcp` loggers.
- `uvicorn.run(..., log_config=None)` to prevent uvicorn from clobbering handlers.
- Raw query demoted from INFO to DEBUG; `query_len=N query_sha1=...` emitted at INFO.

**Stack:** `structlog>=25.4`.

**Avoids:** CONCERNS.md raw-query-at-INFO gap; uvicorn log-config clobber anti-pattern.

### Phase 3: Lifespan + Graceful Shutdown

**Rationale:** required before the client's retry/timeout refactor (because the retry policy lives on `SearXNGClient.__init__`, and restructuring without lifespan in place is harder to test). Also closes the active requirement "Graceful shutdown — wire `SearXNGClient.aclose()` into a Starlette `lifespan` handler."

**Delivers:**
- `_lifespan_cm` async contextmanager in `server.py`.
- Composed with FastMCP session-manager lifespan via `inner.router.lifespan_context` mutation (with a fallback `_LifespanComposer` ASGI wrapper documented as an alternative).
- Integration test that asserts `client.aclose()` fires on shutdown AND that startup fires before the first request (explicitly tests for SDK bug `#1300`).
- `mcp[cli]` pinned to a specific version that passes the startup-hook test.

**Research flag:** Pitfall 3 — this phase has a known P0 bug in the upstream SDK. Plan for a fallback: if the `router.lifespan_context` mutation doesn't fire startup reliably on the pinned version, wire shutdown at the uvicorn-server level instead. Document the decision in CONVENTIONS.md.

**Avoids:** Pitfall 3.

### Phase 4: Client Hardening (Retries + Granular Timeouts + Total Budget)

**Rationale:** self-contained change inside one file (`searxng_client.py`); depends on logging being in place (retry attempts should log) but is otherwise independent.

**Delivers:**
- `httpx.Timeout(connect=5, read=15, write=5, pool=5)` — reduced from flat 30s.
- `tenacity.AsyncRetrying` (or `stamina.retry`) wrapping `.search()`, `.config()`, new `.probe()`.
- Retry predicate: `ConnectError`, `ReadTimeout`, `RemoteProtocolError`, + 5xx-only status check (502/503/504).
- **Never retries 4xx.** Explicit test.
- `asyncio.wait_for(..., timeout=SEARXNG_TOTAL_BUDGET)` wrapping the whole retry+search flow (default 30s, tune below client tool-call timeout).
- `SEARXNG_MAX_RETRIES`, `SEARXNG_TOTAL_BUDGET`, `SEARXNG_CONNECT_TIMEOUT` env vars.
- `follow_redirects=False` (Pitfall 25 — prevents credential leakage on cross-host redirect).
- Tests via `respx`: inject 2×503 then 200 → retry succeeds; inject 3×503 → raises; inject 4xx → never retried; inject sleep > total budget → raises `TimeoutError` in ~budget seconds.

**Stack:** `stamina>=25.2` (wraps `tenacity` transitively).

**Avoids:** Pitfalls 14, 15, 25.

### Phase 5: Request Logging Middleware

**Rationale:** needs (2) to be useful; needs to sit outside of `BearerAuth` so it can capture 401 final statuses.

**Delivers:**
- `RequestLogMiddleware` (pure ASGI — Phase 6 will establish the pattern).
- Structured per-request log entries: `method`, `path`, `client_ip`, `status`, `duration_ms`, `tool_name` (when derivable).
- Added to `build_app()` between `RateLimitMiddleware` (Phase 7) and `BearerAuthMiddleware`.

### Phase 6: Pure-ASGI Middleware Rewrite + Spec Compliance

**Rationale:** this is the critical cross-cutting refactor. It fixes Pitfalls 1 (Origin validation), 2 (`BaseHTTPMiddleware` deprecation), 4 (bearer case sensitivity), and 11 (DNS rebinding defense) in one consolidated change. Subsequent middleware (rate limit, request log) should target the pure-ASGI form so tests never need to be rewritten.

**Delivers:**
- `BearerAuthMiddleware` rewritten as pure ASGI (`async def __call__(self, scope, receive, send)`).
- **Origin-header validation** against `MCP_ALLOWED_ORIGINS` env var. 403 on mismatch. Allow if Origin header is absent (non-browser clients).
- **Case-insensitive bearer scheme parsing** (`scheme.lower() != "bearer"` → 401; `compare_digest` only the token portion).
- **Structured auth-failure logging** (client_ip + classification, no token material).
- `MCP_HOST` default changed from `0.0.0.0` to `127.0.0.1`.
- Tests for: missing `Origin` → allow; `Origin: https://evil.example` → 403; `bearer <key>` (lowercase) → 200; `BEARER <key>` → 200; `Authorization: Basic xxx` → 401; empty `Authorization:` → 401.

**Research flag:** cross-cutting refactor touching working code; a `/gsd-research-phase` pass confirming the pure-ASGI middleware pattern against the pinned Starlette version is recommended before execution.

**Avoids:** Pitfalls 1, 2, 4, 11.

### Phase 7: Rate Limiting + Deep `/readyz`

**Rationale:** needs (5) so that 429 rejections show up in the request log, and (6) so the pure-ASGI middleware pattern is established. Also needs (4) so `/readyz` can use the client's probe method with its own short timeout.

**Delivers:**
- `RateLimitMiddleware` (pure ASGI, outermost). `/healthz` + `/readyz` bypass list.
- `slowapi` integration spike (per STACK.md MEDIUM-confidence flag) OR a hand-rolled in-process per-IP bucket if slowapi integration proves fiddly against FastMCP routing.
- `MCP_PROXY_HEADERS` + `MCP_FORWARDED_ALLOW_IPS` env vars; `uvicorn.run(..., proxy_headers=..., forwarded_allow_ips=...)` (Pitfall 17).
- `@mcp.custom_route("/readyz")` handler, **authenticated** (no bypass).
- `SearXNGClient.probe()` with short timeout, not sharing retry budget.
- Tests: rate-limit trips after N requests; `/healthz` + `/readyz` never rate-limited; `/readyz` unauth → 401; `/readyz` with upstream down → 503; reverse-proxy X-Forwarded-For → rate-limit keys on real client IP.

**Research flag:** `slowapi` + FastMCP routing integration is MEDIUM confidence. Spike before committing; hand-rolled fallback is acceptable.

**Avoids:** Pitfalls 17, and the "readyz as DoS amplifier" anti-pattern.

### Phase 8: stdio Transport Entry Point

**Rationale:** independent of the HTTP middleware stack. Uses the lifespan from Phase 3.

**Delivers:**
- `argparse` in `__main__.py` for `--stdio`.
- `run_stdio()` helper in `server.py` that wraps `mcp.run_stdio_async()` in `_lifespan_cm`.
- **Stdout-pollution guards** (Pitfall 13): explicit `stream=sys.stderr` for all logging; `warnings.filterwarnings` or `logging.captureWarnings(True)`; subprocess test that asserts stdout contains only well-framed JSON.
- `MCP_API_KEY` still required by `Settings`; documented workaround in README ("set to any value in stdio mode").

**Avoids:** Pitfall 13.

### Phase 9: Bundled SearXNG Compose

**Rationale:** needs (7) so `/readyz` exists for the compose healthcheck, and needs (4) so the MCP server can survive SearXNG's startup delay without flapping. This phase is **riskier than the single-container shape** because it commits to owning someone else's container configuration.

**Delivers:**
- `./searxng/settings.yml` with `formats: [html, json]`, `limiter: false`, `public_instance: false`, `secret_key: "${SEARXNG_SECRET_KEY}"`.
- `SEARXNG_SECRET_KEY` in `.env.example` with `openssl rand -hex 32` instructions (or a first-run generation script).
- Updated `docker-compose.yml`: `searxng` service on internal bridge network (NOT host-published), bind-mounted settings, explicit healthchecks with `start_period: 60s`, `depends_on: condition: service_healthy`.
- `docker-compose.override.yml.example` for users with their own upstream.
- MCP server's healthcheck graduates to `/readyz` with `MCP_API_KEY` injected into the probe.
- CI smoke test: fresh clone + generate key + `docker compose up` + poll until healthy + `curl` returns JSON → assert all in <90s.

**Research flag:** Pitfalls 5, 6, 7, 16 all cluster here. A `/gsd-research-phase` pass verifying current SearXNG image defaults against the pinned image digest is recommended before execution.

**Avoids:** Pitfalls 5, 6, 7, 16, 31.

### Phase 10: Reproducible Builds + Dockerfile Hardening

**Rationale:** operational and independent of code changes. Can ship alongside any later phase.

**Delivers:**
- `uv.lock` committed.
- `Dockerfile` uses `uv sync --frozen --no-dev --compile-bytecode`, `python:3.12-slim-bookworm@sha256:<digest>`, multi-stage with `chown` on the venv, `ENV PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy`.
- `.dockerignore` (excludes `.env`, `.claude/`, `.planning/`, `tests/`, etc.).
- `.github/dependabot.yml` for `uv`, `docker`, `github-actions`.
- `pyproject.toml` upper bounds on direct deps (`mcp[cli]>=1.2.0,<2.0.0` style).
- Post-build smoke test: `docker run --rm $IMAGE python -c "import mcp_searxng.server; print('ok')"`.

**Avoids:** Pitfalls 21, 26, 30.

### Phase 11: CI + Release Pipeline

**Rationale:** needs (1) to have tests to run, (10) to have a lockfile to cache, and the whole hardening sequence stable enough to smoke-test.

**Delivers:**
- `.github/workflows/ci.yml` — on every PR and push to main: `ruff check`, `ruff format --check`, `pytest`, `docker build` (smoke, no push).
- `.github/workflows/release.yml` — on `push: tags: ['v*']` only. **Native arm64 matrix** (`ubuntu-24.04` + `ubuntu-24.04-arm`), NOT QEMU. `docker/metadata-action@v6` for semver tagging (`X.Y.Z`, `X.Y`, `latest`). Attestations (SBOM, provenance). Post-publish anonymous pull smoke test.
- `permissions: { contents: read, packages: write, id-token: write, attestations: write }` on the release workflow.
- Tag-only release trigger sidesteps Dependabot permission weirdness (Pitfall 27).

**Research flag:** native arm64 runners are GA but each PR's first attempt should be watched. Document runtime expectations.

**Avoids:** Pitfalls 9, 20, 27.

### Phase 12: FEATURES Milestone — Complete `/search` Parameter Coverage

**Rationale:** small and independent of the hardening sequence. Could actually ship at any point, but the testing milestone (Phase 1) should land first so the negative-scope guardrail tests can be written. Logically lives near the end because the hardening phases need to be stable for the public v1 tag, and features shouldn't precede tests.

**Delivers:**
- `time_range: Literal["day", "week", "month", "year"] | None` in `server.py`.
- `timeout_limit: float | None = None` in `server.py`.
- Docstring updates: add `query` response key, document `!!bang` / `:lang` / `<N` inline syntax.
- Input hardening cross-cut: cap `timeout_limit` at `≤ SEARXNG_TOTAL_BUDGET - epsilon` (flagged in FEATURES.md as an Input-Hardening concern).
- Negative tests: `enabled_plugins`, `autocomplete`, `image_proxy`, `theme` are not accepted parameters.

**Avoids:** future drift where a well-meaning contributor re-opens scope by adding UI-only params.

### Phase 13: OSS Publishing Prep + Documentation

**Rationale:** final step before tag. Needs the name decision (Decision #1 above) resolved.

**Delivers:**
- README with: threat model section (DNS rebinding, bearer token entropy, host binding), quick-start that works on a fresh clone in <5 minutes, Inspector connection instructions, reverse-proxy section, "Not affiliated with other `mcp-searxng` projects" note (if name is kept).
- `CHANGELOG.md` in Keep a Changelog format for v0.1.0.
- `SECURITY.md` via GitHub's template; private vulnerability reporting enabled in repo settings.
- SPDX-License-Identifier headers in every `.py` file (optional but reduces friction for adoption by corporate OSS scanners).
- `CONTRIBUTING.md` covering local dev, lint, test, and the docker-compose dev loop.
- Max 4 badges in README (CI, Version, License, GHCR link).
- Post-publish checklist: flip GHCR package visibility to public, verify anonymous pull, verify multi-arch manifest.

**Avoids:** Pitfalls 10, 20, 23, 28, 32, 33.

### Phase Ordering Rationale

- **Testing refactor first (Phase 1)** because Pitfalls 8/19/22 make the current module-level pattern untestable; every downstream refactor needs test safety-nets.
- **Logging second (Phase 2)** because everything emits logs and you want them structured from day one.
- **Lifespan third (Phase 3)** because the client refactor in Phase 4 is easier with lifespan already in place.
- **Client hardening fourth (Phase 4)** because it's self-contained and unblocks `/readyz`.
- **Middleware rewrite and middleware stack (Phases 5-7)** because the pure-ASGI rewrite fixes four pitfalls at once and every new middleware should target the new pattern.
- **stdio (Phase 8)** is independent but depends on lifespan; any point after Phase 3 works.
- **Bundled compose (Phase 9)** is riskiest but needs `/readyz` (Phase 7) to boot properly.
- **Reproducible builds and CI (Phases 10-11)** are operational and can ship late.
- **Features (Phase 12)** is small and could ship anywhere after Phase 1, but fits naturally near the end as a pre-tag sweep.
- **Publishing prep (Phase 13)** is the final pre-tag step — it depends only on Phase 1 (tests) for CI to be real and Decision #1 (name) to be resolved.

### Research Flags

Phases likely needing a `/gsd-research-phase` pass during planning:

- **Phase 3 (Lifespan):** Pitfall 3 is an active P0 bug in the upstream SDK; verify the pinned `mcp[cli]` version's lifespan behavior against an integration test before committing to the `router.lifespan_context` mutation path. Fallback plan (uvicorn-level shutdown) needs explicit sign-off.
- **Phase 6 (Middleware rewrite):** the pure-ASGI middleware pattern against FastMCP's `streamable_http_app()` needs verification that passing through `scope["type"] == "lifespan"` doesn't interfere with the session manager's own lifespan handling.
- **Phase 7 (Rate limiting):** `slowapi` + FastMCP routing integration is MEDIUM confidence per STACK.md. Spike before committing; hand-rolled bucket is an acceptable fallback.
- **Phase 9 (Bundled compose):** SearXNG image defaults (healthcheck endpoint, secret_key refusal message, limiter defaults) should be verified against the pinned image digest at execution time, not research time.
- **Phase 11 (Release pipeline):** first multi-arch release attempt should be watched for native arm64 runner behavior; document runtime expectations.

Phases with well-understood patterns (skip deep research):

- **Phase 1 (Testing):** `pytest` + `respx` + `httpx.ASGITransport` is textbook.
- **Phase 2 (Logging):** `structlog` + `ProcessorFormatter` is documented.
- **Phase 4 (Client hardening):** `tenacity`/`stamina` + granular `httpx.Timeout` is textbook.
- **Phase 8 (stdio):** `mcp.run_stdio_async()` is SDK-stable; only the stdout-pollution guards need attention.
- **Phase 10 (Reproducible builds):** `uv.lock` + digest pin is documented.
- **Phase 12 (Features):** three well-scoped changes in one file.
- **Phase 13 (Docs):** no code risk.

---

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | Every library version verified on PyPI and GitHub Marketplace April 2026. Only MEDIUM is `slowapi` (slow release cadence + FastMCP integration ergonomics — flagged as spike-before-merge). |
| Features | HIGH | Every parameter verified against current `searxng/searxng` master branch source (`webadapter.py`, `webutils.py`, `preferences.py`, `query.py`) — not training data. Anti-features also verified, not assumed. |
| Architecture | HIGH | Every non-trivial claim sourced to specific lines in the installed SDK source (`fastmcp/server.py`, `starlette/applications.py`, `starlette/routing.py`). Middleware ordering proven against Starlette source, not described. |
| Pitfalls | HIGH | Every critical pitfall anchored to official docs, open GitHub issues on canonical repositories, or MCP spec text. Moderate pitfalls have MEDIUM confidence where empirical (compatibility matrices, respx matcher behavior). |

**Overall confidence: HIGH.** The research did its job — the weak points are explicit and flagged, the strong points are sourced, and nothing is guessed from training data.

### Gaps to Address

1. **Which MCP clients does the owner actually need to support?** The client compatibility matrix in PITFALLS.md §24 lists Claude Desktop (stdio), Claude Code CLI (all), Cline (Streamable HTTP), Continue (SSE or Streamable HTTP), MCP Inspector, Cursor. The `stateless_http=True` decision depends on which of these are required. Resolve during requirements.

2. **Is the bundled compose a v1 must-have, or acceptable to defer?** Phase 9 carries the most risk of the whole roadmap (Pitfalls 5, 6, 7, 16, 31 all cluster there) because it commits you to maintaining SearXNG configuration alongside your own. If timeline pressure is real, shipping v0.1.0 with a minimal "bring your own SearXNG" compose and deferring the bundled version to v0.2.0 is defensible. Decide during roadmap sign-off.

3. **Lifespan strategy (router mutation vs. uvicorn bypass).** Both are legitimate; pick one before Phase 3 executes and document in CONVENTIONS.md. The decision probably rests on whether you want the graceful-shutdown story extensible (mutation path) or bulletproof-against-SDK-bugs (uvicorn bypass).

4. **Do we want a `/readyz` at all in v1?** The planning research assumes yes, but an authenticated deep-health check adds complexity. If `/healthz` (shallow liveness) is sufficient for the intended deployment, `/readyz` + the probe method + the compose healthcheck graduation all become deferrable. Small decision with moderate architectural fanout.

5. **`mcp[cli]` pinning strategy.** Currently `mcp[cli]>=1.2.0` (no upper bound, Pitfall 30). The floor is generous; the ceiling is absent. Before v0.1.0, pick and test a specific minor version (e.g., `mcp[cli]>=1.2.0,<2.0.0`) AND verify Pitfall 3 (lifespan-on-startup) against it. If the chosen version has the bug, either fall back to uvicorn-level shutdown (Decision #3 above) or test a different version.

6. **Input hardening milestone interaction with `timeout_limit`.** FEATURES.md flags that `timeout_limit` should be capped at `≤ SEARXNG_TOTAL_BUDGET - epsilon` during the Input-hardening milestone. This is a policy choice (cap silently, warn, or reject?) that hasn't been made. Low-urgency but worth resolving before Phase 12 execution.

---

## Sources

### Primary (HIGH confidence — verified April 2026)

**MCP Specification and SDK:**
- MCP Streamable HTTP Transport spec (2025-03-26) — Origin validation MUST, 127.0.0.1 bind SHOULD
- modelcontextprotocol/python-sdk Issue #1300 — Lifespan does not execute on startup streamable-http (active P0, v1.13.1-1.18.0)
- modelcontextprotocol/python-sdk Issue #1304 — Lifespan enters/exits per request with stateless_http=True
- Installed SDK source: `fastmcp/server.py:205, :279-300, :705-751, :753-790, :950-1045, :1044`

**SearXNG (verified against upstream master):**
- `searxng/searxng` source: `searx/webadapter.py` (authoritative param parser), `searx/webutils.py::get_json_response` (8 response keys), `searx/preferences.py` (UI-only keys), `searx/query.py` (inline syntax parser), `searx/search/models.py` (`SearchQuery.time_range` includes "week")
- SearXNG Search API docs
- SearXNG Limiter docs

**Starlette source (installed SDK):**
- `starlette/applications.py::add_middleware` + `build_middleware_stack` — last-added-first-executed proof
- `starlette/routing.py:583` — `Router.lifespan_context` public attribute
- Kludex/starlette Issue #1678 — `BaseHTTPMiddleware` deprecation

**httpx:**
- encode/httpx Issue #2058, discussions #2489, #2959, #3163 — event loop binding
- HTTPX Transports documentation — `retries` param scope (connect only)

**GitHub Actions / GHCR:**
- GitHub Changelog: arm64 hosted runners GA for public repos (2025-08-07)
- docker/metadata-action v6, docker/build-push-action v7, astral-sh/setup-uv v8

**RFCs and Security:**
- RFC 7235 §2.1 — auth scheme case insensitivity
- DNS Rebinding Exposes Internal MCP Servers (Straiker)

**uv / Docker reproducibility:**
- Using uv in Docker (official guide)
- Production-ready Python Docker Containers with uv (Hynek)

**Library documentation:**
- structlog standard-library integration
- stamina GitHub

### Secondary (MEDIUM confidence)

- slowapi docs and GitHub — slow release cadence, integration ergonomics unclear
- respx test case examples — matcher quirks are documented but moving target
- MCP Inspector Issues #750, #879, #905 — client compat caveats
- MCP Server stdout pollution (Postman community)

### Name Collision Verification

- ihor-sokoliuk/mcp-searxng (TypeScript) — Docker Hub `isokoliuk/mcp-searxng:latest`, Dec 2024
- mcp-searxng on PyPI — third project, unrelated
- searxng-mcp, searxng-simple-mcp, mcp-server-searxng on PyPI — additional namespace crowding
