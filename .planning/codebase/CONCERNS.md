# Concerns

**Analysis Date:** 2026-04-09

This is a single-commit pre-production repo. "Concern" here means: *something that should be hardened or resolved before this server is trusted with real traffic.* Not all concerns are bugs — many are intentional scoping decisions that will need to be revisited as the project matures.

**Legend:**
- **Severity:** 🔴 high, 🟡 medium, 🟢 low
- **Category:** security / reliability / tech-debt / performance / operability / observability

---

## 🔴 HIGH

### No automated test suite exists
**Category:** tech-debt / reliability
**Location:** repo-wide; `CLAUDE.md` explicitly acknowledges the gap

There are zero test files, no `tests/` directory, no `conftest.py`, no pytest config, and no testing dependencies in `pyproject.toml`. For an auth-gated proxy handling external input (search queries) and wrapping a third-party API, this is the single largest risk. Auth bypass paths, upstream error handling, and parameter pass-through are all unverified.

**Suggestion:** First phase of any hardening roadmap should be pytest + pytest-asyncio + respx + httpx.AsyncClient ASGI transport. See `TESTING.md` for the full recommended stack and priority order.

---

### No CI pipeline
**Category:** tech-debt / reliability
**Location:** repo-wide — no `.github/workflows/`, no `.gitlab-ci.yml`, nothing

Even with ruff lint and (eventually) pytest, nothing automatically runs them on PR. A contributor could push a broken build. For a project that targets Docker as its canonical deployment, a CI that builds the image and runs `ruff check` + tests is table stakes.

**Suggestion:** Add a minimal GitHub Actions workflow: ruff lint → tests → `docker build`. Gate merge to `main` on all three.

---

### `/healthz` bypass is completely unauthenticated and unconditional
**Category:** security / operability
**Location:** `src/mcp_searxng/server.py:141-142`

```python
if request.url.path == "/healthz":
    return JSONResponse({"status": "ok"})
```

The bypass is intentional (documented in `CLAUDE.md` and the middleware docstring), but:
1. It's a **static 200** — it doesn't actually verify anything. Upstream SearXNG could be dead and `/healthz` would still return OK. The Docker healthcheck in `docker-compose.yml:13-22` inherits this lie.
2. There's no rate limit on `/healthz`. An attacker who discovers the endpoint can use it as a reachability probe or to fingerprint the service without ever presenting credentials.
3. No client IP allowlisting — the bypass applies from any network path.

**Suggestion:** Make `/healthz` a shallow *service* check (return 200 only when the process is healthy — which is what it does) but **add a `/readyz` or deeper check** that verifies upstream SearXNG reachability and is either authenticated or on a separate port/network. Consider whether the Docker healthcheck should hit the deep check instead.

---

## 🟡 MEDIUM

### No rate limiting or auth-failure lockout
**Category:** security
**Location:** `src/mcp_searxng/server.py:127-151` (`BearerAuthMiddleware`)

An attacker can hammer the `/mcp` endpoint with guesses indefinitely. `secrets.compare_digest` prevents timing-based key recovery, but nothing prevents brute force. There is no:
- Per-IP rate limit
- Per-IP failure counter / lockout
- Audit log of failed attempts (see observability concern below)
- Slow-down on repeated failures

For an API key generated with `openssl rand -hex 32`, brute-force is computationally infeasible — but weaker operator-chosen keys are not prevented.

**Suggestion:** Either add `slowapi` (Starlette-compatible) for basic rate limiting, or front the server with a reverse proxy (Caddy/Traefik/Nginx) that handles rate limiting. Document the minimum entropy requirement for `MCP_API_KEY` in `.env.example` more forcefully.

---

### No audit trail for failed authentication
**Category:** observability / security
**Location:** `src/mcp_searxng/server.py:144-150`

When `secrets.compare_digest` returns false, the 401 response goes out but nothing is logged. An operator cannot tell:
- Whether auth failures are happening
- From which IPs
- At what rate
- With what (malformed vs wrong-token vs missing-header)

This is both a detection gap and a compliance gap.

**Suggestion:** Add a `logger.warning(...)` call in the failure branch with `request.client.host`, `request.url.path`, and a classification (`missing`, `malformed`, `wrong_token`). Do not log the presented token, even a prefix — log only that a failure occurred.

---

### No input validation on `query` passthrough
**Category:** security / reliability
**Location:** `src/mcp_searxng/server.py:51-104`, `src/mcp_searxng/searxng_client.py:37-56`

The `query` parameter is forwarded to SearXNG as-is. `categories`, `engines`, `time_range`, and `safesearch` are constrained by `Literal` types at the MCP schema layer, but `query`, `language`, and `engines` (list of free strings) are not:
- No length cap on `query` — a multi-megabyte query string could be sent
- No rejection of control characters
- `language` is a free string (should probably be `Literal["en", "en-US", ...]` or a regex-validated pattern)
- `engines` list items are free strings — a malformed engine name becomes a malformed upstream request

SearXNG itself will reject or sanitize most of this, but bad input means upstream cycles wasted and less-useful errors bubbling back to the client.

**Suggestion:** Add a `max_length` constraint on `query` (e.g., 2048 chars), validate `language` against a known pattern, and optionally validate `engines` items against the result of a cached `list_engines` call.

---

### No timeout coverage on the MCP side
**Category:** reliability / performance
**Location:** `src/mcp_searxng/searxng_client.py:29-35`, `src/mcp_searxng/server.py:50-104`

`SEARXNG_TIMEOUT=30` (default) is set on the upstream `httpx` client — good. But:
- There's no overall request budget on the MCP tool call. A slow upstream followed by JSON parsing followed by response serialization could exceed an MCP client's own timeout without any server-side awareness.
- `httpx` timeout is a single value — it applies to connect + read + write + pool. More granular control (e.g., `httpx.Timeout(connect=5, read=30, write=5, pool=5)`) would fail faster on connection issues.

**Suggestion:** Use `httpx.Timeout(connect=5.0, read=settings.searxng_timeout, write=5.0, pool=5.0)`. Document the tradeoff.

---

### No caching on `list_engines` / upstream `/config`
**Category:** performance / reliability
**Location:** `src/mcp_searxng/searxng_client.py:58-66`, `src/mcp_searxng/server.py:107-124`

Every call to the `list_engines` MCP tool hits upstream `/config`. SearXNG configuration changes rarely (operator restarts). A TTL cache (5 min — 1 hour) would:
- Reduce upstream load
- Make `list_engines` snappy for LLM clients that call it repeatedly
- Provide a stale-but-servable fallback if upstream briefly fails

**Suggestion:** Wrap the call in an in-memory cache with a configurable TTL (`CONFIG_CACHE_TTL=300` env var, default 5 min). Invalidate on process restart — no cross-process coherence needed for a single-container deployment.

---

### No retries on upstream failures
**Category:** reliability
**Location:** `src/mcp_searxng/searxng_client.py:54-55`

A single upstream hiccup (DNS blip, TLS handshake timeout, brief 502) fails the tool call immediately. For an MCP tool that an LLM is calling mid-reasoning, a transient upstream failure means the whole LLM call wastes tokens reasoning about an error instead of the result.

**Suggestion:** Add `httpx` transport-layer retries or use `tenacity` with a short backoff (2-3 attempts, 100ms-500ms-2s). Only retry on `ConnectError`, `ReadTimeout`, and specific 5xx codes. Never retry on 4xx.

---

### No structured logging
**Category:** observability
**Location:** `src/mcp_searxng/__main__.py:13-16`, `src/mcp_searxng/server.py:18,89-95`

Current logging is plain text: `"%(asctime)s %(levelname)s %(name)s %(message)s"`. This is fine for local dev but makes aggregation / querying harder in production (Loki, Datadog, ELK). There are also no:
- Request correlation IDs
- Request duration metrics
- Tool-call outcome (success vs. error vs. 4xx)

**Suggestion:** Add `structlog` or keep stdlib logging with a JSON formatter. Log per-request: `method`, `path`, `client_ip`, `status`, `duration_ms`, `tool_name` (for `/mcp` calls). Keep the plain-text format as an option behind `LOG_FORMAT=text|json`.

---

### `SearXNGClient.aclose()` is defined but never called
**Category:** reliability / tech-debt
**Location:** `src/mcp_searxng/searxng_client.py:68-70`

The method exists — implying graceful cleanup was considered — but nothing calls it. When uvicorn shuts down, the `httpx.AsyncClient` is torn down by Python's GC at process exit, which is generally fine but not ideal (connections aren't closed gracefully, logs may show warnings).

**Suggestion:** Wire `aclose()` into a Starlette `lifespan` handler in `build_app()`. FastMCP + Starlette support this pattern. Alternative: delete `aclose()` entirely if the decision is that process exit is good enough — the dead code is worse than the missing cleanup.

---

### `uv.lock` is not committed
**Category:** reliability / tech-debt
**Location:** repo-wide — no `uv.lock` file

`pyproject.toml` uses floors (`mcp[cli]>=1.2.0`, `httpx>=0.27`, etc.) with no upper bounds and no lockfile. This means:
- Fresh `uv sync` in CI / on a new dev machine will pull the latest versions matching the floors
- A breaking release in a transitive dependency could silently break builds
- Docker builds are non-reproducible across time

**Suggestion:** Commit `uv.lock`. Update via `uv lock --upgrade` on a deliberate cadence. Keep the floors in `pyproject.toml` generous; let the lockfile handle exact pinning.

---

### Base Docker image is not pinned by digest
**Category:** reliability / security
**Location:** `Dockerfile:2`

```dockerfile
FROM python:3.12-slim
```

Tag-based pinning means Docker Hub can move the tag at any time. An image rebuild six months from now may produce a different runtime than the one built today. For a reproducible production deployment, digest pinning is preferred.

**Suggestion:** Pin by digest: `FROM python:3.12-slim@sha256:<digest>`. Update deliberately. Document the cadence.

---

### No `EXPOSE` in Dockerfile
**Category:** operability
**Location:** `Dockerfile:24-25`

The comment explains *why* (port is runtime-driven via `MCP_PORT`), and that's a defensible choice. But `EXPOSE` is metadata for tooling — it doesn't actually publish a port — and some orchestrators and scanners read it for documentation / default behavior. Without `EXPOSE`, tools like `docker inspect` and some Kubernetes ingress automation have to fall back to defaults or fail.

**Suggestion:** Either `EXPOSE 8000` as the documented default (matching `.env.example`), or leave as-is and document the intentional omission in CONTRIBUTING.md.

---

## 🟢 LOW

### `host="0.0.0.0"` default in `Settings` leaks outside Docker
**Category:** security (defense in depth)
**Location:** `src/mcp_searxng/config.py:52-55`

`0.0.0.0` is correct inside Docker, but if someone runs `uv run python -m mcp_searxng` locally without setting `MCP_HOST`, the server binds to all interfaces on their laptop. For a bearer-authed service this is not catastrophic, but `127.0.0.1` would be a safer default for local dev, with Docker Compose explicitly overriding to `0.0.0.0`.

**Suggestion:** Default `mcp_host` to `127.0.0.1` and set `MCP_HOST=0.0.0.0` explicitly in `.env.example` (already there — verify) and in `docker-compose.yml` env overrides.

---

### `/healthz` response content-type is JSON but body is trivial
**Category:** tech-debt / operability
**Location:** `src/mcp_searxng/server.py:142`

`JSONResponse({"status": "ok"})` is fine but includes no version, no upstream status, no uptime. Operators tailing healthchecks get no signal until something breaks.

**Suggestion:** Return `{"status": "ok", "version": __version__, "upstream": "unchecked"}` so that future additions (e.g., upstream depth check) have a natural place to land.

---

### `log_level` default `"INFO"` is hardcoded in both `Settings` and `__main__.py`
**Category:** tech-debt
**Location:** `src/mcp_searxng/config.py:63-65`, `src/mcp_searxng/__main__.py:14,21`

`__main__.py` reads `settings.log_level` correctly, so there's no actual duplication — but `logging.basicConfig(level=...)` and `uvicorn.run(..., log_level=...)` both take the value independently, and uvicorn expects lowercase while Python logging accepts either. The code handles this (`.upper()` and `.lower()`), but a single normalization helper on `Settings` would be cleaner.

**Suggestion:** Add `@property def log_level_python(self) -> str: return self.log_level.upper()` and `log_level_uvicorn` equivalents. Low priority.

---

### Tool functions log at `INFO` level with raw query
**Category:** privacy / observability
**Location:** `src/mcp_searxng/server.py:89-95`

```python
logger.info("search query=%r categories=%s engines=%s pageno=%s", ...)
```

If `LOG_LEVEL=INFO` (the default), every user query is logged to stdout. For a search proxy, queries may contain PII, confidential project names, or other sensitive content. This is an intentional-seeming observability decision but deserves a flag.

**Suggestion:** Either (a) log the query at `DEBUG` instead of `INFO`, or (b) hash/truncate the query at `INFO` (`query_len`, `query_hash`) and reserve full query logging for `DEBUG`. Document the choice in CONTRIBUTING.md so operators know what's captured.

---

### `.dockerignore` is absent
**Category:** tech-debt / security
**Location:** repo-wide — no `.dockerignore` file

`COPY pyproject.toml README.md ./` and `COPY src ./src` are specific (good), so build context leakage is limited. But without `.dockerignore`, the entire repo (including `.env` if someone copies it in, `.git`, `.claude/`, `.planning/` if created) is sent to the Docker daemon as build context on every build. This is slow and a potential leak vector for a future broader `COPY .` or debug build.

**Suggestion:** Add `.dockerignore` with `.git`, `.env*`, `.claude/`, `.planning/`, `__pycache__/`, `.ruff_cache/`, etc.

---

### `dev` optional-dependency group has only ruff
**Category:** tech-debt
**Location:** `pyproject.toml:28-30`

The `dev` extras only include `ruff`. Once tests are added, `pytest` and friends will also need to live here. Flagging so this dimension doesn't get forgotten during the testing phase.

---

## Summary

| Severity | Count |
|----------|-------|
| 🔴 High | 3 |
| 🟡 Medium | 9 |
| 🟢 Low | 6 |

**Top 3 to address first** (highest leverage for least effort):
1. Stand up a pytest suite with the BearerAuthMiddleware as the first target (`TESTING.md` has the priority order)
2. Add a CI pipeline that runs ruff + pytest + `docker build`
3. Upgrade `/healthz` to a two-level check (shallow public, deep authenticated) and verify upstream in the deep version

**What is NOT a concern:**
- `secrets.compare_digest` for token comparison — correct
- `SecretStr` wrapping for `mcp_api_key` and `searxng_password` — correct
- `.env` is gitignored while `.env.example` is committed — correct
- Docker image runs as a non-root user (`mcp` / UID 1001) — correct
- The four-file package structure — intentional and defensible
- Pinning `format=json` on every upstream search call — correct
- List params joined with commas before dispatch — correct for the SearXNG API

---

*Concerns analysis: 2026-04-09*
