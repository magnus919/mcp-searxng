# Phase 2: Structured Logging + Lifespan - Research

**Researched:** 2026-04-10
**Domain:** structlog integration, ASGI lifespan composition, uvicorn logging unification
**Confidence:** HIGH

## Summary

This phase wires structured logging (structlog 25.5.0 with JSON/text toggle) and graceful shutdown (SearXNGClient.aclose via composed ASGI lifespan) so every downstream phase emits parseable logs from day one. The SDK bug #1300 lifespan concern has been **resolved by direct verification**: on mcp 1.27.0 (the installed version), `app.router.lifespan_context` is a writable attribute that accepts a composed async context manager, and the composed lifespan fires reliably on both startup and shutdown via the ASGI lifespan protocol. The structlog ProcessorFormatter pattern for unifying application, uvicorn, httpx, and MCP SDK logs through a single renderer has been verified end-to-end with working code.

**Primary recommendation:** Use the `router.lifespan_context` mutation approach for lifespan composition (8 lines, verified working on mcp 1.27.0 + starlette 1.0.0). Use structlog 25.5.0 with `ProcessorFormatter` and `foreign_pre_chain` to route all stdlib loggers through a single JSON or console renderer, controlled by `LOG_FORMAT=json|text`.

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Use the `router.lifespan_context` mutation approach (simpler ~8-line path). Verified on mcp 1.27.0 that `app.router.lifespan_context` is accessible and holds FastMCP's session-manager lambda. The mutation composes our `_lifespan_cm` around FastMCP's existing lifespan.
- **D-02:** Create a `_lifespan_cm` async contextmanager in `server.py` that opens/closes SearXNGClient. On enter: call `get_client()` to lazily init the client. On exit: call `client.aclose()`. This CM is shared by both HTTP (via `build_app()`) and future stdio (Phase 5).
- **D-03:** Lifespan ordering: our CM wraps FastMCP's session-manager lifespan. `async with _lifespan_cm(): async with original_lifespan(app): yield`. Our CM enters first, exits last -- httpx client stays alive during session manager shutdown.
- **D-04:** If SDK bug #1300 manifests (lifespan startup doesn't fire reliably), the fallback is a `_LifespanComposer` ASGI wrapper that intercepts `scope["type"]=="lifespan"` events. However, on mcp 1.27.0 the attribute exists and is functional, so the mutation path is the primary approach.
- **D-05:** Unskip the TEST-09 stub from Phase 1 (`test_aclose_fires_on_shutdown` in tests/test_stubs.py) and implement the actual test.
- **D-06:** Add `structlog>=25.4` as a runtime dependency. Use `structlog.stdlib.ProcessorFormatter` to unify all loggers through a single renderer.
- **D-07:** New `LOG_FORMAT` env var in Settings: `Literal["json", "text"]`, default `"text"`.
- **D-08:** Create a `configure_logging(settings)` helper function that configures structlog, sets up ProcessorFormatter, passes `log_config=None` to uvicorn.run().
- **D-09:** The logging configuration goes in a new `src/mcp_searxng/logging.py` file.
- **D-10:** Query privacy: replace `logger.info("search query=%r ...")` with `logger.info("search", query_len=len(query), query_sha1=hashlib.sha1(query.encode()).hexdigest()[:12], ...)`. Raw query only at DEBUG.
- **D-11:** Use structlog's `contextvars` integration for per-request field binding foundation. Full request-logging middleware is Phase 4 scope.
- **D-12:** Pin `mcp[cli]>=1.2.0,<2.0.0` in `pyproject.toml`.
- **D-13:** Run `uv lock` after the version pin change.
- **D-14:** Write tests for: lifespan aclose, JSON output format, query_sha1 at INFO, raw query at DEBUG.
- **D-15:** Tests use existing conftest.py fixtures. Lifespan test uses httpx ASGITransport.

### Claude's Discretion
- Exact structlog processor chain (timestamper, log level, stack info, etc.)
- Whether `configure_logging` returns a configured logger or just sets up the global state
- Test file organization for logging tests (new file vs. extending existing)
- Whether to use `structlog.get_logger()` or `logging.getLogger()` in application code

### Deferred Ideas (OUT OF SCOPE)
- Full request-logging middleware (OBS-02) -- Phase 4 scope
- Auth failure audit logging (SEC-06) -- Phase 4 scope
- structlog contextvars for request_id -- middleware that binds them is Phase 4
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| OBS-01 | Structured logging via structlog, JSON/text toggle via LOG_FORMAT | structlog 25.5.0 verified; ProcessorFormatter pattern verified end-to-end; configure_logging() recipe provided |
| OBS-03 | Raw query at DEBUG only; INFO logs query_len + query_sha1 | hashlib.sha1 approach verified; 12-char hex prefix is sufficient for correlation |
| OBS-04 | All loggers (app, uvicorn, httpx, mcp SDK) route through single ProcessorFormatter | foreign_pre_chain verified; uvicorn logger propagation pattern verified; all third-party libs use stdlib logging |
| OBS-05 | Replace basicConfig with configure_logging(); uvicorn.run(log_config=None) | uvicorn 0.44.0 source verified: log_config=None skips dictConfig; log_level still sets uvicorn logger levels |
| REL-04 | SearXNGClient.aclose() fires on graceful shutdown via lifespan | router.lifespan_context mutation verified working on mcp 1.27.0 + starlette 1.0.0; _LifespanComposer fallback documented |
| REL-07 | mcp[cli] pinned with floor and ceiling | Current version 1.27.0; pin to >=1.2.0,<2.0.0 |
</phase_requirements>

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| structlog | 25.5.0 (floor >=25.4) | Structured logging with JSON/text toggle | ProcessorFormatter unifies stdlib + structlog through single renderer; contextvars for per-request binding; ConsoleRenderer for dev, JSONRenderer for prod [VERIFIED: pip index, installed and tested] |

### Supporting (already present)
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| mcp[cli] | 1.27.0 (pin >=1.2.0,<2.0.0) | MCP SDK with FastMCP | Already installed; adding ceiling pin [VERIFIED: importlib.metadata] |
| starlette | 1.0.0 | ASGI framework (via mcp dependency) | Router.lifespan_context used for lifespan composition [VERIFIED: installed version, source inspection] |
| uvicorn | 0.44.0 | ASGI server | log_config=None prevents dictConfig clobbering [VERIFIED: uvicorn.config.configure_logging source] |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| structlog | python-json-logger | No bound context; every log call needs manual `extra={}`. Noisier for per-request fields. |
| structlog | loguru | Monkey-patches stdlib logging globally; fights with uvicorn's own logger config. |
| router.lifespan_context mutation | _LifespanComposer ASGI wrapper | More code (~40 lines), more complex ASGI protocol handling. Only needed if mutation stops working. |

**Installation:**
```bash
uv add "structlog>=25.4"
```

**Version verification:**
- structlog: 25.5.0 (latest as of 2026-04-10) [VERIFIED: pip index versions structlog]
- mcp: 1.27.0 (installed) [VERIFIED: importlib.metadata.version('mcp')]
- starlette: 1.0.0 (installed, constrained by mcp) [VERIFIED: starlette.__version__]
- uvicorn: 0.44.0 (installed, constrained by mcp) [VERIFIED: uvicorn.__version__]

## Architecture Patterns

### Recommended File Changes
```
src/mcp_searxng/
  config.py          # ADD: log_format: Literal["json", "text"] field
  logging.py         # NEW: configure_logging() helper (~50 lines)
  server.py          # ADD: _lifespan_cm(), modify build_app(), update search logging
  __main__.py        # MODIFY: replace basicConfig with configure_logging(), add log_config=None
pyproject.toml       # MODIFY: add structlog dep, pin mcp ceiling
.env.example         # MODIFY: add LOG_FORMAT documentation
tests/
  test_stubs.py      # MODIFY: unskip TEST-09, implement lifespan test
  test_logging.py    # NEW: logging format and query privacy tests
```

### Pattern 1: Lifespan Composition via Router Mutation
**What:** Mutate `app.router.lifespan_context` on the Starlette app returned by `mcp.streamable_http_app()` to compose our cleanup CM around FastMCP's session-manager lifespan.
**When to use:** Always for the HTTP transport path.
**Verified on:** mcp 1.27.0 + starlette 1.0.0 (2026-04-10)

```python
# Source: verified by direct execution on installed mcp 1.27.0
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

@asynccontextmanager
async def _lifespan_cm() -> AsyncIterator[None]:
    """Open resources on startup, close them on shutdown."""
    client = get_client()  # lazily creates SearXNGClient
    try:
        yield
    finally:
        await client.aclose()

def build_app() -> ASGIApp:
    app = mcp.streamable_http_app()

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def composed(a):
        async with _lifespan_cm():
            async with original_lifespan(a):
                yield

    app.router.lifespan_context = composed
    app.add_middleware(
        BearerAuthMiddleware,
        api_key=get_settings().mcp_api_key.get_secret_value(),
    )
    return app
```

**Key ordering constraint:** Our CM enters BEFORE the session manager and exits AFTER it. This keeps the httpx client alive during session manager shutdown (the session manager may fire off final responses).

### Pattern 2: Unified structlog + stdlib Logging
**What:** Single `configure_logging()` function that routes all loggers (app, uvicorn, httpx, mcp) through structlog's ProcessorFormatter.
**When to use:** Called once in `__main__.py` before `build_app()`.

```python
# Source: verified by end-to-end execution on structlog 25.5.0 + uvicorn 0.44.0
import logging
import structlog

def drop_color_message_key(_, __, event_dict):
    """Remove uvicorn's duplicate color_message key."""
    event_dict.pop("color_message", None)
    return event_dict

def configure_logging(level: str, fmt: str) -> None:
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.stdlib.ExtraAdder(),
        drop_color_message_key,
        timestamper,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
    ]

    if fmt == "json":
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

    # Route uvicorn loggers through root
    for name in ("uvicorn", "uvicorn.error"):
        uv_log = logging.getLogger(name)
        uv_log.handlers.clear()
        uv_log.propagate = True

    # Disable uvicorn access log propagation (Phase 4 will handle access logs)
    logging.getLogger("uvicorn.access").handlers.clear()
    logging.getLogger("uvicorn.access").propagate = False
```

### Pattern 3: Query Privacy Logging
**What:** At INFO, log query length and SHA1 prefix. At DEBUG, log raw query.
**When to use:** In the `search` tool function in `server.py`.

```python
# Source: project requirement OBS-03, verified hashlib.sha1 approach
import hashlib

logger = structlog.get_logger("mcp_searxng")

@mcp.tool()
async def search(query: str, ...) -> dict[str, Any]:
    logger.info(
        "search",
        query_len=len(query),
        query_sha1=hashlib.sha1(query.encode()).hexdigest()[:12],
        categories=categories,
        engines=engines,
        pageno=pageno,
    )
    logger.debug("search", query=query)
    # ... rest of function
```

### Anti-Patterns to Avoid
- **Do not pass `log_config` dict to uvicorn.run().** It calls `dictConfig()` which clobbers all handlers set up by structlog. Always use `log_config=None`. [VERIFIED: uvicorn.config.Config.configure_logging source]
- **Do not use `logging.basicConfig()` alongside structlog.** It fights for control of the root handler. The `configure_logging()` function replaces it entirely.
- **Do not propagate `uvicorn.access` logs.** Uvicorn access logs use a specialized formatter with `color_message`. If propagated, they would double-log with garbled formatting. Phase 4 will implement structured access logging via middleware.
- **Do not set `cache_logger_on_first_use=True` in tests.** The cached logger would persist across test boundaries. Use `structlog.reset_defaults()` in test fixtures.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| JSON/text log formatting | Custom `json.dumps()` in log calls | `structlog.processors.JSONRenderer` / `structlog.dev.ConsoleRenderer` | Consistent schema, handles edge cases (exceptions, bytes, nested structures) |
| Unified multi-library logging | Per-library handler configuration | `ProcessorFormatter` with `foreign_pre_chain` | One formatter, one schema for app + uvicorn + httpx + mcp SDK |
| Log context binding | Threading `extra={}` through every call | `structlog.contextvars.merge_contextvars` | Automatic per-request context propagation |
| ASGI lifespan composition | Custom ASGI lifespan protocol handler | `router.lifespan_context` mutation | 8 lines vs 40+ lines; relies on stable Starlette attribute |
| Color message cleanup | Regex filtering of log output | `drop_color_message_key` processor | Uvicorn adds `color_message` extra; one-line processor removes it cleanly |

**Key insight:** The structlog + stdlib integration via `ProcessorFormatter` is the canonical pattern for Python ASGI applications. It solves the "two logging systems" problem (structlog for app code, stdlib for libraries) with a single formatter that handles both.

## Common Pitfalls

### Pitfall 1: uvicorn dictConfig Clobbers structlog Handlers
**What goes wrong:** If you don't pass `log_config=None` to `uvicorn.run()`, uvicorn calls `logging.config.dictConfig()` with its default config, which replaces all handlers on the root logger and uvicorn's own loggers. Your structlog setup is silently destroyed.
**Why it happens:** uvicorn's default behavior is to configure its own logging. This is fine when structlog isn't involved, but catastrophic when it is.
**How to avoid:** Always pass `log_config=None` to `uvicorn.run()`. Still pass `log_level` so uvicorn sets levels on its loggers.
**Warning signs:** Log output suddenly switches from structured JSON to uvicorn's default format after the first request.
**Confidence:** HIGH [VERIFIED: uvicorn.config.Config.configure_logging source, line-by-line inspection]

### Pitfall 2: uvicorn color_message Double Logging
**What goes wrong:** Uvicorn's `ColourizedFormatter` adds a `color_message` key to log records containing ANSI-colored versions of the message. If this key propagates to structlog's renderer, JSON output contains an extra `color_message` field with garbled ANSI escape codes.
**Why it happens:** Uvicorn's logging internals add the extra field on every log record.
**How to avoid:** Include `drop_color_message_key` in the `shared_processors` chain and in `foreign_pre_chain`.
**Warning signs:** JSON log entries contain a `color_message` key with ANSI escape sequences.
**Confidence:** HIGH [VERIFIED: uvicorn.logging source contains `color_message` in v0.44.0]

### Pitfall 3: cache_logger_on_first_use Breaks Test Isolation
**What goes wrong:** structlog's `cache_logger_on_first_use=True` caches the first logger instance created for each logger name. In tests that reconfigure structlog (e.g., to test JSON vs text output), the cached logger uses the OLD config.
**Why it happens:** The cache is module-global and persists across test functions.
**How to avoid:** Use `structlog.reset_defaults()` in a pytest fixture that runs before each logging test. Or use `structlog.testing.capture_logs()` which temporarily overrides the config.
**Warning signs:** Second test in a file sees output from the first test's configuration.
**Confidence:** HIGH [VERIFIED: structlog.reset_defaults() exists; capture_logs() tested and works]

### Pitfall 4: SDK Bug #1300 (Lifespan Not Firing) -- RESOLVED for mcp 1.27.0
**What goes wrong:** The MCP Python SDK bug #1300 reports that lifespan does not execute on startup for `streamable_http_app()`.
**Why it happens:** In some SDK versions, the session manager's lifespan intercepts or replaces user-provided lifespans.
**How to avoid:** The `router.lifespan_context` mutation approach bypasses this entirely. We don't pass a lifespan to `streamable_http_app()` (it doesn't accept one); instead we mutate the resulting app's router attribute after construction. **This has been verified working on mcp 1.27.0 + starlette 1.0.0 with a full ASGI lifespan protocol exercise.**
**Warning signs:** If a future mcp upgrade changes Starlette's Router internals or the attribute name, `build_app()` will fail at startup (loud failure, not silent).
**Confidence:** HIGH [VERIFIED: direct execution test on mcp 1.27.0 showing startup complete + shutdown complete events]

### Pitfall 5: structlog.get_logger() vs logging.getLogger()
**What goes wrong:** Mixing structlog and stdlib loggers in application code creates two different log pipelines. structlog loggers go through structlog's processor chain; stdlib loggers go through the ProcessorFormatter. Both produce correct output, but the API surface is inconsistent.
**Why it happens:** structlog wraps stdlib logging when configured with `LoggerFactory()`, but the wrapper API (`log.info("event", key=val)`) differs from stdlib's API (`log.info("message %s", val)`).
**How to avoid:** Pick one and use it consistently in application code. **Recommendation: use `structlog.get_logger()` in all application modules.** Third-party libraries (uvicorn, httpx, mcp SDK) will continue to use stdlib logging, which is handled by the ProcessorFormatter's `foreign_pre_chain`.
**Warning signs:** Some log entries have `event` key, others have `msg` key in JSON output.
**Confidence:** HIGH [VERIFIED: both paths produce valid JSON through the same renderer]

## Code Examples

### Example 1: Complete configure_logging() Implementation
See "Pattern 2" in Architecture Patterns above. [VERIFIED: end-to-end test on structlog 25.5.0 + uvicorn 0.44.0]

**JSON output (verified):**
```json
{"query_len": 5, "query_sha1": "abc123def456", "event": "search", "level": "info", "logger": "mcp_searxng", "timestamp": "2026-04-10T16:38:53.937637Z"}
```

**Text output (verified):**
```
2026-04-10T16:39:02.462683Z [info     ] search                         [mcp_searxng] query_len=5 query_sha1=abc123def456
```

### Example 2: Lifespan Composition (verified on mcp 1.27.0)
See "Pattern 1" in Architecture Patterns above.

**Execution trace (verified):**
```
Composed lifespan: ENTER (our code)
StreamableHTTP session manager started
Composed lifespan: inner entered (session manager)
[... app serves requests ...]
StreamableHTTP session manager shutting down
Composed lifespan: inner exiting
Composed lifespan: EXIT (our code)
```

### Example 3: Test for Lifespan (aclose fires on shutdown)
```python
# Approach: build the app, exercise ASGI lifespan protocol, assert aclose was called
import asyncio
from unittest.mock import AsyncMock, patch

async def test_aclose_fires_on_shutdown(test_settings):
    """TEST-09: SearXNGClient.aclose() fires on shutdown."""
    import mcp_searxng.server as srv
    srv._settings = test_settings
    srv._client = None

    app = srv.build_app()

    # Track aclose calls
    aclose_called = asyncio.Event()
    original_aclose = None

    async def mock_aclose(self):
        aclose_called.set()
        if original_aclose:
            await original_aclose()

    with patch.object(type(srv.get_client()), "aclose", mock_aclose):
        # Exercise ASGI lifespan
        scope = {"type": "lifespan", "asgi": {"version": "3.0"}}
        startup_done = asyncio.Event()
        shutdown_requested = asyncio.Event()

        async def receive():
            if not startup_done.is_set():
                return {"type": "lifespan.startup"}
            await shutdown_requested.wait()
            return {"type": "lifespan.shutdown"}

        async def send(msg):
            if msg["type"] == "lifespan.startup.complete":
                startup_done.set()

        task = asyncio.create_task(app(scope, receive, send))
        await asyncio.sleep(0.1)  # let startup complete
        shutdown_requested.set()
        await task

    assert aclose_called.is_set(), "SearXNGClient.aclose() was not called on shutdown"

    srv._settings = None
    srv._client = None
```

### Example 4: Test for JSON Log Format
```python
import io
import json
import logging
import structlog

def test_json_log_format():
    """Verify LOG_FORMAT=json produces valid JSON with expected keys."""
    buf = io.StringIO()
    # configure_logging with json format, capturing to buffer
    from mcp_searxng.logging import configure_logging
    configure_logging(level="INFO", fmt="json")

    # Replace root handler with buffer-backed handler
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(root.handlers[0].formatter if root.handlers else None)
    # ... or reconfigure with buffer handler

    log = structlog.get_logger("mcp_searxng")
    log.info("search", query_len=5, query_sha1="abc123def456")

    output = buf.getvalue().strip()
    data = json.loads(output)
    assert data["event"] == "search"
    assert data["query_len"] == 5
    assert data["query_sha1"] == "abc123def456"
    assert "timestamp" in data
    assert data["level"] == "info"
```

### Example 5: Test for Query Privacy
```python
from structlog.testing import capture_logs

def test_query_sha1_at_info_no_raw_query():
    """OBS-03: INFO logs query_sha1, not raw query."""
    with capture_logs() as cap:
        # Call the search tool or the logging code directly
        log = structlog.get_logger("mcp_searxng")
        log.info("search", query_len=5, query_sha1="abc123def456")

    assert len(cap) == 1
    assert "query_sha1" in cap[0]
    assert "query" not in cap[0]  # raw query must not be at INFO
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `logging.basicConfig()` | structlog `ProcessorFormatter` | structlog 21.x+ (stable API since) | Unified JSON/text output across all loggers |
| Per-library handler config | `foreign_pre_chain` on ProcessorFormatter | structlog 21.x+ | One config point for all stdlib loggers |
| `BaseHTTPMiddleware` lifespan | `router.lifespan_context` mutation | N/A (Starlette attribute stable since 0.20+) | Avoids BaseHTTPMiddleware deprecation |

**Deprecated/outdated:**
- `logging.basicConfig()` for structured logging: Does not support JSON output or field binding.
- structlog `pre_chain` parameter (older API): Replaced by `foreign_pre_chain` in ProcessorFormatter for stdlib log records.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `router.lifespan_context` will remain a public attribute in future starlette versions | Architecture Patterns | build_app() fails at startup -- loud failure, easy to detect. Fallback: _LifespanComposer wrapper. |
| A2 | structlog >=25.4 floor covers all APIs used (25.5.0 verified, 25.4.0 assumed compatible) | Standard Stack | 25.4.0 may lack a feature -- mitigated by >=25.4 floor allowing 25.5.0 resolution |

**Note:** Both assumptions are low-risk. A1 has a documented fallback. A2 is mitigated by the floor allowing the verified version.

## Open Questions

1. **Should `configure_logging` return a logger or just configure global state?**
   - What we know: The function's job is to set up root handlers, configure structlog, and route uvicorn loggers. Application code gets loggers separately via `structlog.get_logger()`.
   - What's unclear: Whether returning a pre-bound logger is useful for the entry point.
   - Recommendation: Just configure global state (return None). The entry point can get its own logger. Simpler API, matches structlog convention.

2. **Test file organization: new test_logging.py or extend existing files?**
   - What we know: Logging tests are a new concern not covered by existing test files. Lifespan test unskips TEST-09 in test_stubs.py.
   - Recommendation: Create `tests/test_logging.py` for OBS tests. Move the TEST-09 implementation from test_stubs.py to a new `tests/test_lifespan.py` (or keep it in test_stubs.py and just unskip + fill in). Planner's discretion.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.12+ | Runtime | Yes | 3.12.11 | -- |
| uv | Package management | Yes | (installed) | -- |
| structlog | OBS-01 | Not yet installed | 25.5.0 available | Install via `uv add` |
| mcp[cli] | Core | Yes | 1.27.0 | -- |
| pytest | Tests | Yes (dev dep) | 9.0.3 | -- |
| pytest-asyncio | Tests | Yes (dev dep) | 1.3.0 | -- |

**Missing dependencies with no fallback:** None.

**Missing dependencies with fallback:**
- structlog: Not installed yet. Will be added as runtime dependency during phase execution. Installation verified: `uv add "structlog>=25.4"` resolves to 25.5.0.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.0.3 + pytest-asyncio 1.3.0 |
| Config file | `pyproject.toml` [tool.pytest.ini_options] |
| Quick run command | `uv run pytest tests/test_logging.py tests/test_stubs.py -x -v` |
| Full suite command | `uv run pytest -v` |

### Phase Requirements to Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| OBS-01 | LOG_FORMAT=json produces valid JSON; LOG_FORMAT=text produces console output | unit | `uv run pytest tests/test_logging.py::test_json_format -x` | No -- Wave 0 |
| OBS-03 | query_sha1 at INFO, raw query at DEBUG only | unit | `uv run pytest tests/test_logging.py::test_query_privacy_info -x` | No -- Wave 0 |
| OBS-04 | All loggers route through single ProcessorFormatter | unit | `uv run pytest tests/test_logging.py::test_stdlib_logs_through_formatter -x` | No -- Wave 0 |
| OBS-05 | configure_logging replaces basicConfig; log_config=None passed | unit | `uv run pytest tests/test_logging.py::test_configure_logging -x` | No -- Wave 0 |
| REL-04 | aclose() fires on shutdown via lifespan | integration | `uv run pytest tests/test_stubs.py::test_aclose_fires_on_shutdown -x` | Yes (skip stub) |
| REL-07 | mcp[cli] version pin in pyproject.toml | unit | `uv run pytest tests/test_logging.py::test_mcp_version_pin -x` | No -- Wave 0 |

### Sampling Rate
- **Per task commit:** `uv run pytest tests/test_logging.py tests/test_stubs.py -x -v`
- **Per wave merge:** `uv run pytest -v`
- **Phase gate:** Full suite green (20 existing + new tests pass, skip stubs for future phases remain)

### Wave 0 Gaps
- [ ] `tests/test_logging.py` -- covers OBS-01, OBS-03, OBS-04, OBS-05
- [ ] Framework install: `uv add "structlog>=25.4"` -- required before tests can import structlog

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | No | N/A (auth unchanged this phase) |
| V3 Session Management | No | N/A |
| V4 Access Control | No | N/A |
| V5 Input Validation | Yes (LOG_FORMAT field) | pydantic Literal["json", "text"] validation |
| V6 Cryptography | No | N/A |

### Known Threat Patterns for This Phase

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Query leakage in logs | Information Disclosure | OBS-03: SHA1 hash at INFO, raw only at DEBUG |
| Secret leakage in structured log fields | Information Disclosure | Never bind MCP_API_KEY or passwords to structlog context; SecretStr prevents accidental str() |
| Log injection via crafted queries | Tampering | structlog's JSONRenderer escapes all values; no f-string interpolation in log calls |

## Sources

### Primary (HIGH confidence)
- mcp SDK 1.27.0 source code (installed): `FastMCP.streamable_http_app()` inspected via `inspect.getsource()` -- confirmed `lifespan=lambda app: self.session_manager.run()` on line creating Starlette app
- starlette 1.0.0 source code (installed): `Router.__init__` inspected -- confirmed `self.lifespan_context` as public settable attribute
- uvicorn 0.44.0 source code (installed): `Config.configure_logging` inspected -- confirmed `log_config=None` skips dictConfig; confirmed `color_message` still present in `uvicorn.logging`
- structlog 25.5.0 (installed and tested): All APIs verified by direct execution
- Direct execution tests: lifespan composition, JSON output, text output, capture_logs, reset_defaults -- all verified locally

### Secondary (MEDIUM confidence)
- [Logging setup for FastAPI, Uvicorn and Structlog (Gist)](https://gist.github.com/nymous/f138c7f06062b7c43c060bf03759c29e) -- ProcessorFormatter + foreign_pre_chain pattern
- [Setting Up Structured Logging in FastAPI with structlog (ouassim.tech)](https://ouassim.tech/notes/setting-up-structured-logging-in-fastapi-with-structlog/) -- drop_color_message_key pattern, uvicorn logger routing
- [structlog API docs](https://www.structlog.org/en/stable/api.html) -- API reference (403 on fetch but APIs verified by direct import)
- [modelcontextprotocol/python-sdk Issue #1300](https://github.com/modelcontextprotocol/python-sdk/issues/1300) -- lifespan bug report

### Tertiary (LOW confidence)
- None -- all findings verified by direct execution on installed packages.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- structlog 25.5.0 installed, all APIs verified by execution
- Architecture (lifespan): HIGH -- router.lifespan_context mutation verified end-to-end on mcp 1.27.0
- Architecture (logging): HIGH -- ProcessorFormatter + foreign_pre_chain verified with JSON and text output
- Pitfalls: HIGH -- all pitfalls verified against installed source code

**Research date:** 2026-04-10
**Valid until:** 2026-05-10 (stable libraries, low churn)
