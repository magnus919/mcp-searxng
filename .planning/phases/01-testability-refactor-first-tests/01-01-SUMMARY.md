---
phase: 01-testability-refactor-first-tests
plan: 01
subsystem: server-core, test-infrastructure
tags: [refactor, testability, pytest, lazy-init]
dependency_graph:
  requires: []
  provides: [lazy-init, test-fixtures, pytest-infra]
  affects: [server.py, __main__.py, pyproject.toml]
tech_stack:
  added: [pytest, pytest-asyncio, respx]
  patterns: [lazy-singleton, fixture-injection, ASGI-transport-testing]
key_files:
  created:
    - tests/__init__.py
    - tests/conftest.py
    - tests/test_smoke.py
  modified:
    - src/mcp_searxng/server.py
    - src/mcp_searxng/__main__.py
    - pyproject.toml
decisions:
  - "Lazy accessors (get_settings/get_client) with module-level None caches, not dependency injection, to minimize refactor scope"
  - "Removed host=/port= from FastMCP constructor since they are only used by run_streamable_http_async() which we never call"
  - "pytest-asyncio auto mode with function-scoped event loops to prevent cross-test contamination"
  - "conftest.py directly mutates srv._settings and srv._client for injection, with teardown reset to None"
metrics:
  duration: "~2.5 minutes"
  completed: "2026-04-10T16:18:00Z"
  tasks_completed: 2
  tasks_total: 2
  files_created: 3
  files_modified: 3
---

# Phase 01 Plan 01: Lazy Init + Test Infrastructure Summary

Refactored server.py to use lazy get_settings()/get_client() accessors instead of module-level Settings()/SearXNGClient() instantiation, enabling import without .env; added pytest/pytest-asyncio/respx dev dependencies and created shared test fixtures (conftest.py) with per-test ASGI app injection via httpx.ASGITransport.

## Changes Made

### Task 1: Refactor server.py + __main__.py

**server.py:**
- Removed `settings = Settings()` and `client = SearXNGClient(settings)` at module scope (lines 20-21)
- Added `_settings: Settings | None = None` and `_client: SearXNGClient | None = None` module-level caches
- Added `get_settings() -> Settings` and `get_client() -> SearXNGClient` lazy accessor functions
- Removed `host=settings.mcp_host, port=settings.mcp_port` from `FastMCP(...)` constructor (not needed for streamable_http_app())
- Updated `search()` tool: `client.search(...)` to `get_client().search(...)`
- Updated `list_engines()` tool: `client.config()` to `get_client().config()`
- Updated `build_app()`: `settings.mcp_api_key` to `get_settings().mcp_api_key`

**__main__.py:**
- Changed import from `from .server import build_app, settings` to `from .server import build_app, get_settings`
- Assigned `s = get_settings()` once at top of `main()`, used `s.log_level`, `s.mcp_host`, `s.mcp_port`

### Task 2: Test infrastructure

**pyproject.toml:**
- Added `pytest>=9`, `pytest-asyncio>=1.3`, `respx>=0.23` to `[project.optional-dependencies] dev`
- Added `[tool.pytest.ini_options]` with `asyncio_mode = "auto"`, `asyncio_default_test_loop_scope = "function"`, `asyncio_default_fixture_loop_scope = "function"`
- Replaced empty `[dependency-groups] dev = []` with the pytest config section

**tests/conftest.py:**
- `test_settings` fixture: Creates Settings with dummy values (no .env needed)
- `app` fixture: Injects test settings into server module, builds ASGI app, tears down after test
- `http_client` fixture: Async httpx client with ASGITransport and pre-set bearer token

**tests/test_smoke.py:**
- Single async test confirming pytest + pytest-asyncio auto mode works

## Verification Results

| Check | Result |
|-------|--------|
| `import mcp_searxng.server` without .env | OK (no ValidationError) |
| `ruff check` on modified files | All checks passed |
| `ruff format --check` on modified files | Already formatted |
| `pytest --collect-only` | 1 test collected |
| `pytest tests/test_smoke.py -x -q` | 1 passed |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Lint] Fixed import sorting in tests/conftest.py**
- **Found during:** Task 2 verification
- **Issue:** ruff I001 reported unsorted import block (httpx before pytest)
- **Fix:** Ran `ruff check --fix tests/conftest.py`
- **Files modified:** tests/conftest.py
- **Commit:** 55fb971

**2. [Rule 2 - Missing files] Included full project source in commit**
- **Found during:** Commit preparation
- **Issue:** The entire src/ directory, pyproject.toml, Dockerfile, and other project files were untracked (only .planning/ had been committed previously). Committing just server.py and __main__.py without their dependencies (config.py, searxng_client.py, __init__.py) would create an incoherent commit.
- **Fix:** Included all project source files, config, and infrastructure files in the commit
- **Files added:** .env.example, .gitignore, CONTRIBUTING.md, Dockerfile, LICENSE.md, README.md, docker-compose.yml, pyproject.toml, src/mcp_searxng/__init__.py, src/mcp_searxng/config.py, src/mcp_searxng/searxng_client.py, uv.lock

## Decisions Made

1. **Lazy accessors over DI**: Used `get_settings()`/`get_client()` with global caches rather than a dependency injection framework. Simplest change that achieves testability.
2. **Removed host/port from FastMCP**: These kwargs only feed `run_streamable_http_async()` which we never call (we use `streamable_http_app()` + uvicorn). Removing them avoids a Settings() call at import time.
3. **Function-scoped event loops**: `asyncio_default_test_loop_scope = "function"` prevents cross-test state leakage via shared event loops.
4. **Direct module mutation for injection**: `srv._settings = test_settings` in conftest.py is the simplest injection mechanism. Teardown resets to None to prevent cross-test contamination (threat T-1-01 mitigated).

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1+2 | 55fb971 | refactor(01-01): lazy init + test infrastructure |

## Requirements Addressed

- **TEST-01**: pytest/pytest-asyncio/respx installed, `uv run pytest` runnable
- **TEST-02**: httpx.ASGITransport fixture created in conftest.py for in-process ASGI testing
- **TEST-03**: Module-level client singleton eliminated; per-test SearXNGClient via fixture injection

## Self-Check: PASSED

All 7 claimed files exist on disk. Commit 55fb971 verified in git log.
