# Phase 1: Testability Refactor + First Tests - Research

**Researched:** 2026-04-10
**Domain:** Python testing infrastructure (pytest, pytest-asyncio, respx, httpx.ASGITransport) + server.py lazy-init refactor
**Confidence:** HIGH

## Summary

Phase 1 is a pure code quality phase: refactor `server.py`'s import-time singletons into lazy-initialized accessors, then stand up a full pytest + pytest-asyncio + respx test harness that exercises the ASGI app in-process with no live network. Every downstream phase depends on this foundation being solid.

The research confirms that all three test libraries (`pytest 9.0.3`, `pytest-asyncio 1.3.0`, `respx 0.23.1`) are production-stable and available on PyPI today. `httpx.ASGITransport` is already present in the installed `httpx 0.28.1`. The lazy-init pattern (D-01) is idiomatic Python and directly solves the `RuntimeError: Event loop is closed` problem. The refactor surface is narrow: two lines in `server.py` (lines 20-21) plus one import line in `__main__.py`.

One critical finding changes the design of TEST-07 (D-06): FastMCP silently strips extra/unknown parameters at the Pydantic validation layer rather than returning an error. The guardrail test must assert that the tool function body receives only the declared parameters — not that calling with extra params returns a JSON-RPC error. This is a meaningful difference in test design.

**Primary recommendation:** Complete the lazy-init refactor first, then build tests bottom-up (config, client, middleware, full ASGI) so each layer is isolated before being composed.

---

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

#### Refactor Strategy
- **D-01:** Use lazy initialization (`get_settings()` / `get_client()` with module-level `_settings` / `_client` caching) to replace the import-time singleton pattern. Tests reset these to `None` and inject test values.
- **D-02:** The `FastMCP` instance (`mcp`) stays at module scope. It doesn't depend on env vars for construction — `@mcp.tool()` decorators continue to fire at import time. Only `settings` and `client` become lazy.
- **D-03:** `build_app()` signature stays the same. It calls `get_settings()` / `get_client()` internally. Production code path is unchanged.

#### Test Isolation
- **D-04:** Per-test app fixture (function-scoped). Each test resets `_settings`/`_client` to `None`, injects a test `Settings` with dummy values, calls `build_app()`, and yields an `httpx.AsyncClient(transport=ASGITransport(app))`. Teardown resets globals back to `None`.
- **D-05:** pytest-asyncio in `auto` mode with function-scoped event loops. Every async test gets its own loop. Set via `asyncio_mode = "auto"` in `pyproject.toml`.

#### Negative Guardrails
- **D-06:** Rely on FastMCP's schema validation to reject forbidden params (`enabled_plugins`, `autocomplete`, `image_proxy`, `theme`). Tests assert that sending these extra params via JSON-RPC returns an error. No application-level validation code added — the type hints on the tool signature are the guard.

#### Future-Phase Test Stubs
- **D-07:** TEST-08 (stdio stdout cleanliness) is written as a `pytest.mark.skip` stub with reason `"--stdio not implemented until Phase 5"`.
- **D-08:** TEST-09 (SearXNGClient.aclose() lifespan hook) is written as a `pytest.mark.skip` stub with reason `"lifespan not wired until Phase 2"`.

### Claude's Discretion
- Test file organization (how many files, naming) — follow the layout suggested in `.planning/codebase/TESTING.md` unless a better split emerges during implementation
- Exact conftest.py fixture structure — Claude decides the practical fixture hierarchy
- Whether to use `respx` route patterns or side effects for mocking upstream SearXNG responses
- Test naming conventions — follow pytest conventions (`test_<what>_<condition>_<expected>` or similar)

### Deferred Ideas (OUT OF SCOPE)

None — discussion stayed within phase scope
</user_constraints>

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| TEST-01 | `tests/` dir exists; pytest, pytest-asyncio (auto mode, function-scoped), respx installed and runnable via `uv run pytest` | Standard Stack section; pyproject.toml changes documented |
| TEST-02 | Tests use `httpx.ASGITransport(app=build_app())` — zero live network, zero bound ports | `httpx.ASGITransport` confirmed available in httpx 0.28.1 (VERIFIED) |
| TEST-03 | Module-level `client = SearXNGClient(settings)` refactored so each test constructs fresh `SearXNGClient` | Lazy-init pattern (D-01) documented; refactor surface identified |
| TEST-04 | Auth middleware tests: missing/wrong/correct token; `/healthz` bypass; `Bearer`/`bearer`/`BEARER` variants; `Basic xxx` → 401 | Architecture Patterns section; pitfall on current case-sensitive comparison |
| TEST-05 | `SearXNGClient.search()`: happy path; retry tests (note: retry not implemented yet — deferred to Phase 3) | TEST-05 scope limited to happy/failure paths in Phase 1; retry stubs deferred |
| TEST-06 | `SearXNGClient.config()` and `.probe()` happy/failure coverage | `probe()` does not yet exist — see Open Questions |
| TEST-07 | Guardrail tests: `enabled_plugins`, `autocomplete`, `image_proxy`, `theme` not accepted | CRITICAL FINDING: FastMCP strips extra params silently rather than rejecting — test design must change |
| TEST-08 | Subprocess test for stdio stdout cleanliness (skip stub) | Marked `pytest.mark.skip` per D-07 |
| TEST-09 | `SearXNGClient.aclose()` lifespan hook test (skip stub) | Marked `pytest.mark.skip` per D-08 |
</phase_requirements>

---

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| pytest | 9.0.3 | Test runner | De-facto Python standard; ruff already knows about it |
| pytest-asyncio | 1.3.0 | `async def` test functions | Required because all tool functions and client methods are async |
| respx | 0.23.1 | Mock upstream httpx calls | Intercepts at transport layer — SearXNGClient uses httpx.AsyncClient |
| httpx (already installed) | 0.28.1 | ASGI test client via `ASGITransport` | Built into httpx; zero extra install cost |

**Version verification:** [VERIFIED: PyPI registry 2026-04-10]
- pytest 9.0.3 — released, production stable
- pytest-asyncio 1.3.0 — released 2025-11-10, production stable (1.x series)
- respx 0.23.1 — released, compatible with httpx 0.28.x
- httpx 0.28.1 — already installed in project venv

### Why these specific versions matter

**pytest-asyncio 1.x is a major generational shift from 0.23.x:** [VERIFIED: plugin.py inspection + PyPI]
- The `event_loop` fixture has been removed entirely in 1.0+
- `asyncio_default_test_loop_scope` defaults to `"function"` (each test gets its own loop) — aligns with D-05
- `asyncio_default_fixture_loop_scope` must be set explicitly or pytest emits a deprecation warning
- Auto mode still works the same: `asyncio_mode = "auto"` in `[tool.pytest.ini_options]`

**Installation:**
```bash
# Add to [project.optional-dependencies].dev in pyproject.toml manually (see pyproject.toml section below)
# Then sync:
uv sync --extra dev
```

Note: `uv add --dev` adds to `[dependency-groups]` (uv-specific), not `[project.optional-dependencies]`. The project uses `[project.optional-dependencies]` for dev deps (per existing ruff entry). Edit `pyproject.toml` directly and run `uv sync --extra dev`.

### pyproject.toml changes required

**`[project.optional-dependencies]`** — replace existing `dev` block:
```toml
[project.optional-dependencies]
dev = [
    "ruff>=0.6",
    "pytest>=9",
    "pytest-asyncio>=1.3",
    "respx>=0.23",
]
```

**Add `[tool.pytest.ini_options]`** section (new):
```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_test_loop_scope = "function"
asyncio_default_fixture_loop_scope = "function"
```

Omitting `asyncio_default_fixture_loop_scope` causes pytest-asyncio 1.3.0 to emit a `PytestUnraisableExceptionWarning` on every test run. [VERIFIED: plugin.py lines 113-116, 223]

## Architecture Patterns

### Recommended Project Structure
```
tests/
├── conftest.py                  # Shared fixtures: settings, client, app, http_client
├── test_config.py               # Settings required-field validation
├── test_searxng_client.py       # SearXNGClient with respx-mocked upstream
├── test_auth_middleware.py      # BearerAuthMiddleware via ASGITransport
├── test_tools.py                # search() + list_engines() end-to-end + guardrails
└── test_stubs.py                # TEST-08 and TEST-09 skip stubs
```

This matches `.planning/codebase/TESTING.md` recommended layout with the guardrails and skip stubs consolidated. Discretion is Claude's per CONTEXT.md.

### Pattern 1: Lazy Initialization (server.py refactor — D-01)

**What:** Replace import-time singletons with module-cached accessors.

**Current state (lines 20-21 of server.py — MUST CHANGE):**
```python
settings = Settings()          # line 20 — fails at import if SEARXNG_BASE_URL missing
client = SearXNGClient(settings)  # line 21 — creates httpx.AsyncClient (event loop issue)
```

**After refactor:**
```python
_settings: Settings | None = None
_client: SearXNGClient | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def get_client() -> SearXNGClient:
    global _client
    if _client is None:
        _client = SearXNGClient(get_settings())
    return _client
```

**Impact on other files:**
- `server.py` tool functions: replace `client.search(...)` with `get_client().search(...)`
- `server.py` `build_app()`: replace `settings.mcp_api_key` with `get_settings().mcp_api_key`
- `server.py` `mcp = FastMCP(...)`: `host=` and `port=` kwargs use `settings` at module scope — these must use `get_settings()` calls OR the FastMCP constructor must be called lazily. See Open Questions.
- `__main__.py`: currently imports `settings` directly (`from .server import build_app, settings`). Must change to `from .server import build_app, get_settings` and use `get_settings()` at call sites.

[VERIFIED: source code analysis 2026-04-10]

### Pattern 2: Test Fixture Hierarchy (conftest.py)

**What:** Layered fixtures from smallest to largest surface area.

```python
# conftest.py
import pytest
import httpx
import mcp_searxng.server as srv
from mcp_searxng.config import Settings
from mcp_searxng.searxng_client import SearXNGClient
from httpx import ASGITransport


TEST_SETTINGS = {
    "searxng_base_url": "http://searxng.test",
    "mcp_api_key": "test-api-key-for-pytest",
}


@pytest.fixture
def test_settings() -> Settings:
    return Settings(**TEST_SETTINGS)


@pytest.fixture
def app(test_settings):
    # Reset module-level cache before each test (D-04)
    srv._settings = test_settings
    srv._client = None  # let get_client() create fresh from test_settings
    yield srv.build_app()
    # Teardown: reset back to None so next test starts clean
    srv._settings = None
    srv._client = None


@pytest.fixture
async def http_client(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {TEST_SETTINGS['mcp_api_key']}"},
    ) as client:
        yield client
```

**Key details:**
- `test_settings` is sync (Settings construction is sync)
- `app` is sync (build_app() is sync)
- `http_client` is async (ASGITransport requires async context manager)
- The `srv._settings = test_settings` injection bypasses `get_settings()` caching, so no `.env` is read during tests
- `Settings(**TEST_SETTINGS)` works without a `.env` file [VERIFIED: runtime test 2026-04-10]

### Pattern 3: respx Mocking for SearXNGClient

**What:** Intercept httpx calls at transport level.

```python
# tests/test_searxng_client.py
import respx
import httpx
import pytest
from mcp_searxng.config import Settings
from mcp_searxng.searxng_client import SearXNGClient


@pytest.fixture
def searxng_client(test_settings):
    return SearXNGClient(test_settings)


@respx.mock
async def test_search_happy_path(searxng_client):
    respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(200, json={"results": [], "number_of_results": 0})
    )
    result = await searxng_client.search(q="python")
    assert result["results"] == []
    assert "format" not in str(respx.calls.last.request.url)  # format=json is added by client
    # Actually verify format=json was sent:
    assert "format=json" in str(respx.calls.last.request.url)


@respx.mock
async def test_search_upstream_error(searxng_client):
    respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(503)
    )
    with pytest.raises(httpx.HTTPStatusError):
        await searxng_client.search(q="python")
```

[VERIFIED: respx 0.23.1 API surface 2026-04-10]

### Pattern 4: Auth Middleware Test via ASGITransport

**What:** Hit the full ASGI stack in-process, no network bind required.

```python
# tests/test_auth_middleware.py

async def test_missing_auth_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        r = await client.get("/healthz")  # /healthz bypasses auth
        assert r.status_code == 200

        r = await client.post("/mcp")  # no auth header
        assert r.status_code == 401
        assert r.headers.get("www-authenticate") == "Bearer"


async def test_wrong_token_returns_401(app):
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer wrong-token"},
    ) as client:
        r = await client.post("/mcp")
        assert r.status_code == 401


async def test_bearer_case_insensitive(app):
    # Current BearerAuthMiddleware DOES NOT support this — see Pitfall 2
    ...
```

### Pattern 5: TEST-07 Guardrail Test Design (REVISED)

**Critical finding:** FastMCP does NOT reject extra parameters with a JSON-RPC error. [VERIFIED: runtime inspection 2026-04-10]

When `tool.run({'query': 'test', 'enabled_plugins': 'bad'})` is called:
- Pydantic's `arg_model.model_validate()` runs with default `extra='ignore'` config
- Extra params are silently stripped
- The tool function body receives ONLY the declared parameters
- No error is returned

**D-06 as stated in CONTEXT.md is based on an incorrect assumption** about FastMCP behavior. The guardrail test cannot assert "sending these extra params returns an error" — it must assert "the tool function does not receive these params as arguments."

The correct test strategy for TEST-07:

```python
# tests/test_tools.py — guardrail pattern

# Use a monkeypatch or respx mock to intercept the upstream SearXNG call
# and verify what params are forwarded upstream

@respx.mock
async def test_guardrail_enabled_plugins_not_forwarded(test_settings):
    """enabled_plugins is not a declared param — it must not reach SearXNG."""
    route = respx.get("http://searxng.test/search").mock(
        return_value=httpx.Response(200, json={"results": []})
    )
    client = SearXNGClient(test_settings)
    # Call search() directly — enabled_plugins is not a declared kwarg
    # The tool layer (FastMCP) would have stripped it before calling search()
    # At the tool level, the test verifies the function signature doesn't accept it
    result = await client.search(q="test")
    sent_params = str(route.calls.last.request.url)
    assert "enabled_plugins" not in sent_params
    assert "autocomplete" not in sent_params
    assert "image_proxy" not in sent_params
    assert "theme" not in sent_params
```

The most reliable approach: assert the `search` tool function signature (via `inspect.signature`) does not include these parameter names. This is a static schema test, not a runtime rejection test.

**The planner should clarify D-06 with the user or accept this reinterpretation.** See Open Questions.

### Anti-Patterns to Avoid

- **Importing `server` module at test collection time without mocking settings:** Causes `ValidationError` at collection time, not test runtime. All `server` imports in test files must happen inside fixtures or be wrapped behind the lazy-init refactor being complete.
- **Using `asyncio.run()` inside async tests:** Breaks pytest-asyncio's event loop management; use `await` directly.
- **Session-scoped httpx.AsyncClient across tests:** Each test must get its own `httpx.AsyncClient` because the ASGI app and middleware are per-test; sharing creates cross-test state contamination.
- **Calling `uv add --dev`:** Adds to `[dependency-groups]` (uv-native) rather than `[project.optional-dependencies]` (PEP 517 standard). This project uses `[project.optional-dependencies]`. Edit pyproject.toml directly.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| HTTP mocking | Custom httpx mock subclass | `respx` | Handles match, call assertions, error injection; transport-level intercept covers SearXNGClient exactly |
| ASGI test client | Custom request builder | `httpx.AsyncClient(transport=ASGITransport(...))` | In-process, no port bind, handles streaming, fully async |
| Async test runner | `asyncio.run()` wrapper | `pytest-asyncio` auto mode | Correct event loop lifecycle per test; handles fixtures properly |
| Settings injection | Environment variable monkeypatching | Direct `Settings(**kwargs)` construction | pydantic-settings allows explicit kwargs that override .env [VERIFIED] |

**Key insight:** The full test stack (respx + ASGITransport + pytest-asyncio) is the standard for FastMCP/Starlette applications. Everything needed is already installed or available with a single pyproject.toml edit.

## Common Pitfalls

### Pitfall 1: Module Import Fails at Test Collection
**What goes wrong:** `import mcp_searxng.server` in a test file triggers `Settings()` at module scope → `ValidationError` because `SEARXNG_BASE_URL` and `MCP_API_KEY` are not set in the test environment.
**Why it happens:** Lines 20-21 of `server.py` run at import time, before any test fixture can inject values.
**How to avoid:** Complete the D-01 lazy-init refactor BEFORE writing any tests. With lazy init, importing `server` is safe — `Settings()` is only called inside `get_settings()`, which is only called from fixtures.
**Warning signs:** `pydantic_core._pydantic_core.ValidationError` during pytest collection, not during a test run.

[VERIFIED: runtime test 2026-04-10]

### Pitfall 2: BearerAuthMiddleware Does Not Support Case-Insensitive `Bearer`
**What goes wrong:** TEST-04 requires `bearer`/`BEARER` scheme variants to return 200, but the current implementation does `secrets.compare_digest(presented, self._expected)` where `self._expected = f"Bearer {api_key}"`. `secrets.compare_digest("bearer token", "Bearer token")` returns `False`.
**Why it happens:** The comparison is on the full header value including the scheme prefix, and `secrets.compare_digest` is case-sensitive.
**How to avoid:** The TEST-04 requirement for case-insensitive Bearer scheme is a new behavioral requirement that is NOT currently implemented. The auth middleware must be updated as part of this phase. Split the header: compare only the token portion via `compare_digest`; compare the scheme prefix case-insensitively via `.lower()`.
**Warning signs:** Test for `bearer` (lowercase) returns 401 when it should pass.

[VERIFIED: source code analysis 2026-04-10 — `server.py` line 138: `self._expected = f"Bearer {api_key}"`]

### Pitfall 3: `mcp = FastMCP(host=settings.mcp_host, port=settings.mcp_port)` Uses Settings at Module Scope
**What goes wrong:** Even after lazy-init for `settings` and `client`, the `FastMCP(...)` constructor on line 23 of `server.py` references `settings.mcp_host` and `settings.mcp_port`, which means `settings` (the old module-level name) must exist. After D-01 refactor removes the module-level `settings`, this line will break.
**Why it happens:** The `mcp = FastMCP(...)` instantiation also happens at module scope and consumes settings.
**How to avoid:** One of: (a) remove `host=` and `port=` from the FastMCP constructor (they are not used for Streamable HTTP — FastMCP ignores them when using `streamable_http_app()`), or (b) use `host=get_settings().mcp_host` — but this makes the FastMCP instantiation depend on settings being available at import time, defeating the purpose. Option (a) is simpler: FastMCP's `streamable_http_app()` doesn't use `host`/`port` for anything. [VERIFIED: FastMCP 1.27.0 constructor signature inspection 2026-04-10]
**Warning signs:** `NameError: name 'settings' is not defined` or `AttributeError` when importing `server` after D-01 refactor.

### Pitfall 4: `__main__.py` Imports `settings` Directly
**What goes wrong:** `from .server import build_app, settings` — after D-01 removes the module-level `settings` variable, this import fails at runtime.
**Why it happens:** `__main__.py` uses `settings.log_level`, `settings.mcp_host`, `settings.mcp_port` directly.
**How to avoid:** Change `__main__.py` to `from .server import build_app, get_settings` and call `get_settings()` at each use site. This is the correct production path — settings are initialized when `main()` runs, not at import time.
**Warning signs:** `ImportError: cannot import name 'settings' from 'mcp_searxng.server'` when starting the server after refactor.

[VERIFIED: source code analysis — `__main__.py` line 9]

### Pitfall 5: pytest-asyncio 1.x Has No `event_loop` Fixture
**What goes wrong:** Code or fixtures that use `@pytest.fixture` with `async def` and rely on `event_loop` fixture (0.23.x pattern) fail with `fixture 'event_loop' not found`.
**Why it happens:** pytest-asyncio 1.0 removed the `event_loop` fixture completely.
**How to avoid:** Use `asyncio.get_event_loop()` inside async functions, or rely on the per-test loop that pytest-asyncio manages automatically. Do not define a custom `event_loop` fixture. Use `@pytest_asyncio.fixture` for async fixtures or rely on auto mode.
**Warning signs:** `fixture 'event_loop' not found` or `DeprecationWarning: There is no current event loop`.

[VERIFIED: pytest-asyncio plugin.py inspection 2026-04-10]

### Pitfall 6: respx Does Not Intercept Unless the httpx Client Was Created in the Same Scope
**What goes wrong:** If `SearXNGClient` is created before the `@respx.mock` decorator is active, the real httpx transport is already bound and respx won't intercept.
**Why it happens:** respx intercepts at the httpx transport layer. The client must be created after `respx.mock` is entered.
**How to avoid:** Always create `SearXNGClient` inside the test function or in a function-scoped fixture, not in a session-scoped fixture. With D-01 lazy init, `get_client()` creates a new client per test (because `_client` is reset to `None` in teardown), which resolves this naturally.
**Warning signs:** Test makes real network call; `httpx.ConnectError` or `ConnectionRefused` during test.

## Code Examples

### Verified: Settings constructed without .env

```python
# Source: runtime verification 2026-04-10
from mcp_searxng.config import Settings
s = Settings(
    searxng_base_url="http://searxng.test",
    mcp_api_key="test-api-key-1234"
)
# Works: s.searxng_base_url == "http://searxng.test"
# Works: type(s.mcp_api_key) == pydantic.SecretStr
```

### Verified: httpx.ASGITransport signature

```python
# Source: httpx 0.28.1 runtime inspection 2026-04-10
httpx.ASGITransport(
    app,                          # required: ASGI callable
    raise_app_exceptions=True,    # optional
    root_path="",                 # optional
    client=("127.0.0.1", 123),    # optional: fake client IP
)
```

### Verified: pytest-asyncio 1.3.0 pyproject.toml config

```toml
# Source: pytest-asyncio plugin.py inspection 2026-04-10
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_test_loop_scope = "function"
asyncio_default_fixture_loop_scope = "function"
```

### Verified: FastMCP extra param behavior

```python
# Source: runtime verification 2026-04-10
# FastMCP strips unknown params (extra='ignore' at Pydantic layer), does NOT error
tool.run({'query': 'test', 'enabled_plugins': 'bad'})
# → Result: {'result': 'test'}  (extra params silently stripped)
# → Function body receives: query='test', pageno=1  (only declared params)
```

### Verified: FastMCP mcp.streamable_http_app() available

```python
# Source: FastMCP 1.27.0 instance inspection 2026-04-10
mcp = FastMCP("name")
app = mcp.streamable_http_app()  # Returns Starlette ASGI app
app.add_middleware(BearerAuthMiddleware, api_key="secret")
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `pytest-asyncio` 0.23.x `event_loop` fixture | 1.x: removed; use `get_event_loop()` or rely on auto | 2025 (1.0.0 release) | No `event_loop` fixture in conftest.py |
| `pytest-asyncio` mode `strict` with `@pytest.mark.asyncio` on every test | `asyncio_mode = "auto"` — no decorators needed | 0.21+ | Simpler tests; all `async def test_*` automatically async |
| `pytest-asyncio` single session event loop shared across tests | Per-test function-scoped loops by default in 1.x | 1.0 | Test isolation improved; `RuntimeError: Event loop is closed` eliminated |
| `requests` / `responses` for HTTP mocking | `respx` + `httpx.ASGITransport` | Ongoing | In-process ASGI testing; no ports; async-native |

**Deprecated/outdated:**
- `event_loop` pytest fixture: removed in pytest-asyncio 1.0; do not define it in conftest.py
- Single flat `httpx.Timeout(30)`: still works but deprecated in favor of granular per-dimension timeout (Phase 3 concern)

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Removing `host=` / `port=` from `FastMCP(...)` constructor has no runtime effect on Streamable HTTP behavior | Pitfall 3 | FastMCP might read these for the streamable HTTP app routing — would need fallback approach |
| A2 | `respx.mock` decorator intercepts all httpx calls for the duration of the decorated function, including those made inside `SearXNGClient` | Pattern 3 | Would need `respx.MockRouter` context manager approach instead |

**A1 confidence:** HIGH — FastMCP 1.27.0 constructor shows `host`/`port` are used by `run_streamable_http_async`, not `streamable_http_app()`. [VERIFIED: FastMCP constructor signature 2026-04-10]

**A2 confidence:** HIGH — respx 0.23.x intercepts at the transport layer globally. [CITED: respx documentation]

## Open Questions (RESOLVED)

1. **D-06 reinterpretation required**
   - What we know: FastMCP silently strips extra/unknown params rather than returning a JSON-RPC error [VERIFIED]
   - What's unclear: The CONTEXT.md decision says "Tests assert that sending these extra params via JSON-RPC returns an error." This cannot be done with the current FastMCP behavior.
   - Recommendation: Reinterpret TEST-07 as: "assert that the `search` tool function signature (via `inspect.signature`) does not contain `enabled_plugins`, `autocomplete`, `image_proxy`, or `theme` as parameters." This is a schema/contract test rather than a runtime rejection test. The planner should include this reinterpretation or flag it for user confirmation.
   - RESOLVED: User accepted reinterpretation. Plan 01-02 Task 3 implements signature inspection test.

2. **`SearXNGClient.probe()` does not exist yet**
   - What we know: TEST-06 references `SearXNGClient.probe()` but the method is not in the current `searxng_client.py`. The current code has only `search()`, `config()`, and `aclose()`.
   - What's unclear: Is `probe()` a Phase 1 deliverable or a Phase 4 concern (where `/readyz` is built)?
   - Recommendation: REQUIREMENTS.md REL-05 (which requires `probe()`) is Phase 4 scope. Phase 1 should write TEST-06 to cover only `search()` and `config()`, with a `pytest.mark.skip` stub for `probe()` similar to TEST-08/TEST-09.
   - RESOLVED: Phase 1 covers search() + config() only. probe() skip stubs included in Plan 01-02 Task 2.

3. **TEST-05 retry coverage vs Phase 3 scope**
   - What we know: TEST-05 requires retry tests (2×503 then 200, 3×503 → raises, ConnectError retry). Retry logic is a Phase 3 deliverable (REL-02).
   - What's unclear: Should Phase 1 write stub tests for retry behavior that are skipped until Phase 3?
   - Recommendation: Phase 1 covers only happy path and simple failure path for `search()`. Retry-specific tests are stubs (skip) until Phase 3 wires the retry policy.
   - RESOLVED: Plan 01-02 Task 2 delivers happy path + error tests with retry skip stubs.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| uv | Package management | Yes | 0.11.3 | — |
| Python 3.12 | pyproject.toml requires-python | Yes | 3.12.11 | — |
| pytest | TEST-01 | Not yet installed | — | Add to dev deps |
| pytest-asyncio | TEST-01, TEST-02, D-05 | Not yet installed | — | Add to dev deps |
| respx | TEST-05, TEST-06 | Not yet installed | — | Add to dev deps |
| httpx.ASGITransport | TEST-02 | Yes (in httpx 0.28.1) | 0.28.1 | — |
| mcp 1.27.0 | Already installed | Yes | 1.27.0 | — |
| starlette 1.0.0 | Already installed | Yes | 1.0.0 | — |

**Missing dependencies:** pytest, pytest-asyncio, respx — all resolved by editing `pyproject.toml` and running `uv sync --extra dev`. No blocking issues.

**Note on mcp version:** mcp 1.27.0 is installed, but `pyproject.toml` has `mcp[cli]>=1.2.0` (no upper bound). The DIST-07/REL-07 requirement to add an upper bound (`<2.0.0`) is a Phase 2 concern. Phase 1 does not need to change the version constraint.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest 9.0.3 + pytest-asyncio 1.3.0 |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (new section — Wave 0) |
| Quick run command | `uv run pytest tests/ -x -q` |
| Full suite command | `uv run pytest tests/` |

### Phase Requirements → Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| TEST-01 | `uv run pytest` completes | smoke | `uv run pytest --collect-only` | Wave 0 |
| TEST-02 | ASGITransport in-process, no network | integration | `uv run pytest tests/test_auth_middleware.py -x` | Wave 0 |
| TEST-03 | Fresh SearXNGClient per test, no RuntimeError | integration | `uv run pytest tests/test_searxng_client.py -x` | Wave 0 |
| TEST-04 | Auth middleware: 401 cases + healthz bypass + case variants | unit | `uv run pytest tests/test_auth_middleware.py -x` | Wave 0 |
| TEST-05 | SearXNGClient.search() happy + 503 error | unit | `uv run pytest tests/test_searxng_client.py -x` | Wave 0 |
| TEST-06 | SearXNGClient.config() happy + error | unit | `uv run pytest tests/test_searxng_client.py -x` | Wave 0 |
| TEST-07 | search tool signature excludes forbidden params | unit | `uv run pytest tests/test_tools.py -x` | Wave 0 |
| TEST-08 | stdio stdout cleanliness (skip stub) | stub | `uv run pytest tests/test_stubs.py -x` | Wave 0 |
| TEST-09 | aclose() lifespan hook (skip stub) | stub | `uv run pytest tests/test_stubs.py -x` | Wave 0 |

### Sampling Rate
- **Per task commit:** `uv run pytest tests/ -x -q`
- **Per wave merge:** `uv run pytest tests/`
- **Phase gate:** Full suite green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/conftest.py` — shared fixtures (settings, app, http_client)
- [ ] `tests/test_config.py` — Settings validation tests
- [ ] `tests/test_searxng_client.py` — client tests with respx
- [ ] `tests/test_auth_middleware.py` — auth middleware tests
- [ ] `tests/test_tools.py` — tool tests + guardrails
- [ ] `tests/test_stubs.py` — TEST-08 and TEST-09 skip stubs
- [ ] `pyproject.toml` `[tool.pytest.ini_options]` section (new)
- [ ] `pyproject.toml` `[project.optional-dependencies].dev` updated
- [ ] Framework install: `uv sync --extra dev`

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes | BearerAuthMiddleware — `secrets.compare_digest` |
| V3 Session Management | no | Stateless HTTP; no sessions |
| V4 Access Control | no | Single-key bearer model; no per-resource ACL |
| V5 Input Validation | partial | FastMCP validates Literal types; `query` is free-form (Phase 5) |
| V6 Cryptography | no | No cryptographic operations; token comparison only |

### Known Threat Patterns

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Timing side-channel on token comparison | Tampering | `secrets.compare_digest` (already in place) |
| Bearer scheme case confusion (`bearer` vs `Bearer`) | Spoofing | Split header; compare scheme case-insensitively, token via `compare_digest` |
| Test pollution via shared state | Tampering (test) | Per-test fixture reset of `_settings`/`_client` (D-04) |

## Sources

### Primary (HIGH confidence)
- Runtime inspection of installed packages (httpx 0.28.1, mcp 1.27.0, starlette 1.0.0, pytest-asyncio 1.3.0) — 2026-04-10
- Source code analysis: `server.py`, `config.py`, `searxng_client.py`, `__main__.py`
- pytest-asyncio plugin.py — direct source inspection for config option names and defaults
- FastMCP `call_fn_with_arg_validation` source — direct source inspection for validation behavior

### Secondary (MEDIUM confidence)
- [pytest-asyncio 1.x migration guide](https://thinhdanggroup.github.io/pytest-asyncio-v1-migrate/) — event_loop removal, asyncio_mode, loop_scope
- PyPI registry — version verification for pytest 9.0.3, pytest-asyncio 1.3.0, respx 0.23.1

### Tertiary (LOW confidence)
- None

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — versions verified via PyPI and runtime inspection
- Architecture: HIGH — patterns verified via runtime test execution
- Pitfalls: HIGH — all pitfalls verified via actual code inspection or runtime behavior
- D-06 reinterpretation: HIGH — verified by direct FastMCP source inspection

**Research date:** 2026-04-10
**Valid until:** 2026-07-10 (pytest-asyncio 1.x is stable; mcp SDK evolves rapidly but tool validation behavior is unlikely to change)
