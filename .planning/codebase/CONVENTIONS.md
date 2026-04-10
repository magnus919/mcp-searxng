# Conventions

**Analysis Date:** 2026-04-09

Conventions observed in-code and documented in `CLAUDE.md` under "MCP SDK conventions used here". These are not aspirational — they are what the four-file package actually does today.

## Language & Runtime

- **Python 3.12+** — enforced by `pyproject.toml` `requires-python = ">=3.12"`.
- **`from __future__ import annotations`** at the top of every `.py` file. Enables forward-reference-friendly type hints without string-quoting.
- **Async-first** for any I/O. All tool functions and all client methods are `async`.
- **No sync HTTP library.** `httpx.AsyncClient` is used exclusively (`src/mcp_searxng/searxng_client.py:29`). Do not introduce `requests` or sync `urllib` for new code.

## Dependency & Build Tooling

- **`uv`** is the sanctioned package manager:
  - `uv sync` — install deps from `pyproject.toml`
  - `uv run <cmd>` — run commands inside the managed venv
- **`hatchling`** is the build backend (`pyproject.toml` `[build-system]`). Wheels package `src/mcp_searxng`.
- **`ruff`** handles lint and format. One tool, no Black/isort/flake8 stack:
  - `uv run ruff check .` — lint
  - `uv run ruff format .` — format
- **Ruff config** (`pyproject.toml`):
  - `line-length = 100`
  - `target-version = "py312"`
  - Lint selectors: `E` (pycodestyle), `F` (pyflakes), `I` (isort), `UP` (pyupgrade), `B` (bugbear), `SIM` (simplify)

## Configuration Pattern

**All config flows through `Settings` (pydantic-settings).** Never call `os.getenv` or `os.environ[...]` directly in new code — add a typed field to `Settings` instead.

Pattern observed in `src/mcp_searxng/config.py`:

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    searxng_base_url: str = Field(..., description="...")  # required
    searxng_timeout: float = Field(default=30.0, description="...")  # optional
    mcp_api_key: SecretStr = Field(..., description="...")  # secret-wrapped
```

**Rules:**
- **Required fields** use `Field(...)` with no default. Startup fails loudly if they are missing.
- **Optional fields** use `Field(default=...)`. Defaults live in `config.py`, not scattered across call sites.
- **Secrets use `SecretStr`** (`mcp_api_key`, `searxng_password`). Call `.get_secret_value()` only at the point of use, never stored in a plain string field.
- **Every field has a `description=`.** The description doubles as documentation in `.env.example` and in tooling.
- **Grouped by domain** with `# --- Section ---` comment banners inside the class body (`Upstream SearXNG`, `MCP server`, `Logging`).

## MCP Tool Registration Conventions

Documented in `CLAUDE.md` and observed in `src/mcp_searxng/server.py`:

1. **Decorate with `@mcp.tool()` at module scope.** Tools are registered as a side effect of importing `server.py` — there is no explicit "register" call. Adding a tool means adding a decorated async function in `server.py` (or creating a fifth file and importing it somewhere `server.py` reaches).

2. **Tools are `async def`.** Never define an MCP tool as a regular function. Even if the body doesn't await anything today, the signature locks in the option.

3. **Docstrings are the tool description.** Clients (including Claude) see the docstring as the tool's description. Write docstrings for an LLM consumer — actionable, specific about return shape, and include an `Args:` section that maps each parameter to a meaningful sentence. See `search` in `server.py:50-104` as the canonical example.

4. **Type hints drive the input schema.** Prefer constrained types over free-form strings:
   - `Literal["day", "month", "year"]` instead of `str`
   - `list[Category]` where `Category = Literal["general", "images", ...]`
   - `Literal[0, 1, 2]` for enumerated integers (e.g., `safesearch`)
   - `int = 1` for paging with an explicit default

   This gives the client validation and autocomplete for free. Loose `str` parameters should only appear when the domain truly is open-ended (e.g., `query`, `language`).

5. **Return `dict[str, Any]` from tools that proxy JSON.** Don't invent a pydantic response model just to re-serialize. The SearXNG JSON shape is documented in the tool docstring instead.

6. **Log at tool entry with structured kwargs.** Pattern from `search`:
   ```python
   logger.info("search query=%r categories=%s engines=%s pageno=%s",
               query, categories, engines, pageno)
   ```
   Use `%r` for values that might contain user input (quotes/escapes visible in logs). Never log secrets or the full `Authorization` header.

## HTTP Client Pattern

Observed in `src/mcp_searxng/searxng_client.py`:

- **Single long-lived `httpx.AsyncClient`** stored on the wrapper instance (`self._client`). Constructed once in `__init__`, reused across requests. Do not create per-call clients.
- **Base URL is `rstrip("/")`-normalized** before being passed to `httpx.AsyncClient(base_url=...)`.
- **Headers, auth, timeout, and redirects** are all set on the client, not per-request.
- **`response.raise_for_status()`** is called on every response. Upstream 4xx/5xx becomes an `httpx.HTTPStatusError` that propagates up to FastMCP, which surfaces it as a tool error to the client.
- **Params are cleaned before dispatch** — `None` values dropped, lists joined with commas, `format` pinned to `json`. SearXNG expects comma-separated list params; `httpx` would otherwise send repeated keys.
- **`aclose()` method exists but is not called anywhere yet.** The process exit cleans up the client. Flag if you add lifecycle management (lifespan handlers, graceful shutdown).

## Middleware Pattern

Observed in `src/mcp_searxng/server.py`:

- **Subclass `starlette.middleware.base.BaseHTTPMiddleware`.** Implement `async def dispatch(self, request, call_next)`.
- **Middleware constructors take configuration as explicit kwargs** (`api_key=...`), not via globals. This keeps `BearerAuthMiddleware` testable in isolation.
- **Build the `Bearer <key>` string once in `__init__`** (`self._expected = f"Bearer {api_key}"`) so `dispatch` only does a comparison.
- **Timing-safe comparison** via `secrets.compare_digest`. Never use `==` for credential comparison.
- **Unauthenticated paths are short-circuited explicitly** (`if request.url.path == "/healthz": return JSONResponse(...)`). The allowlist is intentionally tiny — any new bypass should be questioned.
- **Middleware is attached in `build_app()`**, not at module import. `mcp.streamable_http_app()` is called, then `app.add_middleware(...)` is called before the app is handed to uvicorn. The order matters: middleware added later wraps middleware added earlier.

## Error Handling Posture

What's actually in the code today (no aspiration):

- **Startup errors fail loud.** Missing required `Settings` fields raise `pydantic.ValidationError` at module import, killing the process before uvicorn binds the port.
- **Upstream HTTP errors** bubble up from `response.raise_for_status()` as `httpx.HTTPStatusError`. FastMCP turns these into tool errors returned to the MCP client.
- **Auth failures** return a Starlette `JSONResponse` with `status_code=401` and a `WWW-Authenticate: Bearer` header — never raise.
- **No try/except wrapping** around the `httpx` calls in `searxng_client.py`. Errors are not silenced or reformatted. This is intentional minimalism; if richer error envelopes are needed, add them at the tool layer, not the client layer.
- **No retry logic.** A single upstream failure surfaces immediately to the client.

## Module Layout Per File

Each `.py` file in `src/mcp_searxng/` follows the same top-level structure:

1. **Module docstring** — one line, present tense, describes what the module is (not what it does step-by-step).
2. **`from __future__ import annotations`**
3. **Standard library imports**, sorted by ruff's `I` rule (`import X` before `from X import Y`).
4. **Third-party imports.**
5. **Local relative imports** (`from .config import Settings`).
6. **Module-level state** (only in `server.py`: `settings`, `client`, `mcp`, `logger`).
7. **Type aliases** (e.g., `Category = Literal[...]`).
8. **Class / function definitions.**

## File-Size Posture

The largest file (`server.py`) is ~160 lines. Every file does one thing. **If a file grows past ~250 lines, that's a strong signal to split rather than extend.** The four-file package is intentional and contributors are expected to preserve it.

## Logging

- **Single named logger** per module: `logger = logging.getLogger("mcp_searxng")` in `server.py`.
- **Configured once in `__main__.py`** via `logging.basicConfig(...)` using `settings.log_level`. No other module calls `basicConfig`.
- **Format string** is hardcoded in `__main__.py`: `"%(asctime)s %(levelname)s %(name)s %(message)s"`. No JSON logging yet.

## What to NOT Do

- **Don't** add a sync `requests` call anywhere.
- **Don't** read env vars outside `config.py`.
- **Don't** compare credentials with `==`.
- **Don't** register tools from a file that isn't imported during normal server startup (tool registration is an import-time side effect).
- **Don't** call `mcp.streamable_http_app()` outside of `build_app()` — it should only be called once per process.
- **Don't** log secrets or full auth headers.
- **Don't** add subdirectories inside `src/mcp_searxng/` unless there are multiple cohesive files that belong together.

---

*Conventions analysis: 2026-04-09*
