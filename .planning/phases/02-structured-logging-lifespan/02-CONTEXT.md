# Phase 2: Structured Logging + Lifespan - Context

**Gathered:** 2026-04-10
**Status:** Ready for planning
**Mode:** auto (recommended defaults selected)

<domain>
## Phase Boundary

Wire structured logging (structlog, JSON/text toggle) and graceful shutdown (SearXNGClient.aclose via lifespan handler) so every downstream phase emits parseable logs from day one. Pin the mcp SDK version range.

**Requirements:** OBS-01, OBS-03, OBS-04, OBS-05, REL-04, REL-07

**Success Criteria (from ROADMAP.md):**
1. `LOG_FORMAT=json` produces newline-delimited JSON; `LOG_FORMAT=text` produces human-readable console output — from all loggers (app, uvicorn, httpx, mcp SDK)
2. At INFO, search handler logs `query_len=N query_sha1=...` instead of raw query; raw query appears only at DEBUG
3. On SIGTERM, server shuts down without httpx resource-leak warnings; test asserts `SearXNGClient.aclose()` fires during lifespan shutdown
4. `mcp[cli]` pinned with floor and ceiling (e.g., `>=1.2.0,<2.0.0`)

</domain>

<decisions>
## Implementation Decisions

### Lifespan Wiring (REL-04)
- **D-01:** Use the `router.lifespan_context` mutation approach (simpler ~8-line path). Verified on mcp 1.27.0 that `app.router.lifespan_context` is accessible and holds FastMCP's session-manager lambda. The mutation composes our `_lifespan_cm` around FastMCP's existing lifespan.
- **D-02:** Create a `_lifespan_cm` async contextmanager in `server.py` that opens/closes SearXNGClient. On enter: call `get_client()` to lazily init the client. On exit: call `client.aclose()`. This CM is shared by both HTTP (via `build_app()`) and future stdio (Phase 5).
- **D-03:** Lifespan ordering: our CM wraps FastMCP's session-manager lifespan. `async with _lifespan_cm(): async with original_lifespan(app): yield`. Our CM enters first, exits last — httpx client stays alive during session manager shutdown.
- **D-04:** If SDK bug #1300 manifests (lifespan startup doesn't fire reliably), the fallback is a `_LifespanComposer` ASGI wrapper that intercepts `scope["type"]=="lifespan"` events. The research documents this alternative in ARCHITECTURE.md. However, on mcp 1.27.0 the attribute exists and is functional, so the mutation path is the primary approach.
- **D-05:** Unskip the TEST-09 stub from Phase 1 (`test_aclose_fires_on_shutdown` in tests/test_stubs.py) and implement the actual test. The test should monkeypatch `SearXNGClient.aclose` to track calls, then exercise the lifespan shutdown.

### Structured Logging (OBS-01, OBS-03, OBS-04, OBS-05)
- **D-06:** Add `structlog>=25.4` as a runtime dependency. Use `structlog.stdlib.ProcessorFormatter` to unify all loggers (app, uvicorn, httpx, mcp SDK) through a single renderer.
- **D-07:** New `LOG_FORMAT` env var in Settings: `Literal["json", "text"]`, default `"text"` (developer-friendly). JSON is the recommended container default (set in `.env.example`).
- **D-08:** Create a `configure_logging(settings)` helper function (new file or in `__main__.py`) that:
  - Configures structlog with appropriate processors
  - Sets up `ProcessorFormatter` for stdlib logging integration
  - Passes `log_config=None` to `uvicorn.run()` so uvicorn's default dictConfig doesn't clobber structlog handlers
  - Called once before `build_app()` in `__main__.py`
- **D-09:** The logging configuration goes in a new `src/mcp_searxng/logging.py` file. This is an exception to the "four-file layout" convention — logging setup is a cross-cutting concern that doesn't belong in any of the existing four files, and structlog configuration is substantial enough (~40-60 lines) to justify its own module.
- **D-10:** Query privacy (OBS-03): In the `search` tool function, replace the current `logger.info("search query=%r ...")` with `logger.info("search", query_len=len(query), query_sha1=hashlib.sha1(query.encode()).hexdigest()[:12], ...)`. Log the raw query only at `logger.debug("search query=%r", query)`.
- **D-11:** Use structlog's `contextvars` integration so per-request fields (like `tool_name`) can be bound early and appear on all log lines within a request. However, the full request-logging middleware (OBS-02: `method`, `path`, `client_ip`, `status`, `duration_ms`) is Phase 4 scope — don't build it here.

### SDK Pinning (REL-07)
- **D-12:** Pin `mcp[cli]>=1.2.0,<2.0.0` in `pyproject.toml`. Current installed version is 1.27.0. The floor matches what's already in pyproject.toml. The ceiling at `<2.0.0` protects against breaking changes while allowing minor/patch updates.
- **D-13:** Run `uv lock` after the version pin change to update uv.lock (if it exists) or generate it.

### Test Strategy
- **D-14:** Write tests for:
  - Lifespan: `aclose()` fires on shutdown (unskip TEST-09, implement the real test)
  - Logging: verify JSON output format when `LOG_FORMAT=json`
  - Logging: verify `query_sha1` appears at INFO, raw query does NOT appear at INFO
  - Logging: verify raw query appears at DEBUG
- **D-15:** Tests use the existing conftest.py fixtures. Lifespan test needs to exercise the full ASGI lifespan protocol (startup → shutdown) — use httpx ASGITransport which triggers lifespan events.

### Claude's Discretion
- Exact structlog processor chain (timestamper, log level, stack info, etc.)
- Whether `configure_logging` returns a configured logger or just sets up the global state
- Test file organization for logging tests (new file vs. extending existing)
- Whether to use `structlog.get_logger()` or `logging.getLogger()` in application code (structlog wrapping stdlib is fine either way)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Research
- `.planning/research/SUMMARY.md` §Phase 3 (Lifespan) — build order, research flags, pitfalls
- `.planning/research/ARCHITECTURE.md` §3.2 — lifespan composition patterns, `_LifespanComposer` fallback
- `.planning/research/PITFALLS.md` §3 — SDK bug #1300 details and mitigation
- `.planning/research/STACK.md` — structlog rationale and configuration guidance

### Source Files (modification targets)
- `src/mcp_searxng/server.py` — add `_lifespan_cm`, modify `build_app()` for lifespan composition, update search tool logging
- `src/mcp_searxng/__main__.py` — replace `logging.basicConfig()` with `configure_logging()`, add `log_config=None` to uvicorn.run
- `src/mcp_searxng/config.py` — add `LOG_FORMAT` field
- `src/mcp_searxng/logging.py` — NEW: structlog configuration helper
- `pyproject.toml` — add structlog dep, pin mcp ceiling
- `tests/test_stubs.py` — unskip TEST-09

### Prior Phase Output
- `.planning/phases/01-testability-refactor-first-tests/01-CONTEXT.md` — lazy init decisions (D-01 through D-08)
- `tests/conftest.py` — test fixtures (app, http_client, test_settings)

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `get_settings()` / `get_client()` lazy accessors in server.py — lifespan CM will call these
- `build_app()` seam in server.py — natural place to compose lifespan
- `SearXNGClient.aclose()` already exists (line 68 of searxng_client.py) — just needs to be wired into lifespan
- conftest.py `app` fixture resets `_settings`/`_client` per test — will also need to handle lifespan state

### Established Patterns
- `logging.getLogger("mcp_searxng")` in server.py — will be replaced with structlog
- `logging.basicConfig(...)` in `__main__.py` — will be replaced with `configure_logging()`
- `logger.info("search query=%r ...")` in server.py — will be split into INFO (sha1) + DEBUG (raw)

### Integration Points
- `pyproject.toml` dependencies: add `structlog>=25.4`, pin `mcp[cli]>=1.2.0,<2.0.0`
- `config.py` new field: `log_format: Literal["json", "text"] = Field(default="text")`
- `__main__.py` must pass `log_config=None` to `uvicorn.run()` to prevent dictConfig clobbering
- `.env.example` should document `LOG_FORMAT` with recommended container default `json`

</code_context>

<specifics>
## Specific Ideas

- The `_lifespan_cm` should be defensive: if `get_client()` raises during startup (e.g., bad settings), don't mask the error — let it propagate so the server fails loud
- Consider adding a startup log line inside `_lifespan_cm` that logs the server version and bound address (useful for operators)
- The `query_sha1` should use a short prefix (12 chars) for readability — it's a correlation aid, not a security hash

</specifics>

<deferred>
## Deferred Ideas

- **Full request-logging middleware (OBS-02)** — `method`/`path`/`client_ip`/`status`/`duration_ms` per request is Phase 4 scope (part of the middleware rewrite). Don't build it here.
- **Auth failure audit logging (SEC-06)** — Phase 4 scope. Structured warning on auth failures with classification.
- **structlog contextvars for request_id** — useful but the middleware that binds them is Phase 4. Set up the foundation in this phase's logging config but don't add request-scoped context binding yet.

</deferred>

---

*Phase: 02-structured-logging-lifespan*
*Context gathered: 2026-04-10*
*Decisions auto-selected from research recommendations*
