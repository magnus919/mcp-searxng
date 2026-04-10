# Directory Structure

**Analysis Date:** 2026-04-09

## Top-Level Layout

```
mcp-searxng/
├── CLAUDE.md              # Claude Code project guide (architecture + conventions)
├── CONTRIBUTING.md        # Contributor guide
├── LICENSE.md             # Apache-2.0
├── README.md              # User-facing quick start, tool reference, env vars
├── Dockerfile             # python:3.12-slim, uv install, non-root user
├── docker-compose.yml     # Canonical deployment; reads .env for env + port map
├── pyproject.toml         # PEP 621 metadata, deps, ruff config, hatchling build
├── .env.example           # Template for runtime config — copy to .env
├── .gitignore             # Python cruft, .env, editor state, Claude personal state
├── src/
│   └── mcp_searxng/       # The four-file package (see below)
└── .claude/               # Claude Code project config (committed shared setup)
    ├── agents/            # Shared subagent definitions
    ├── commands/          # Shared slash commands
    ├── hooks/             # Shared hook scripts
    ├── get-shit-done/     # GSD workflow installation (bin/, workflows/, templates/, references/)
    ├── settings.json      # Shared project settings
    └── settings.local.json  # Personal state (gitignored)
```

## Source Package: `src/mcp_searxng/`

The canonical "four-file package" — intentionally thin. Each module has exactly one responsibility.

| File | Purpose | Key Symbols |
|------|---------|-------------|
| `__init__.py` | Package marker | `__version__ = "0.1.0"` |
| `config.py` | Environment → typed settings | `Settings` (pydantic-settings `BaseSettings`) |
| `searxng_client.py` | httpx wrapper for upstream SearXNG | `SearXNGClient` |
| `server.py` | FastMCP tools + auth middleware + ASGI app factory | `mcp`, `search`, `list_engines`, `BearerAuthMiddleware`, `build_app`, `settings`, `client` |
| `__main__.py` | `python -m mcp_searxng` uvicorn entry | `main()` |

**No submodules, no packages-within-packages.** If a new responsibility appears that doesn't fit one of these four files, adding a fifth file is expected — avoid inventing subdirectories unless multiple files need to live together.

## Key Locations

| Thing | Where |
|-------|-------|
| Tool definitions | `src/mcp_searxng/server.py` (`@mcp.tool()` decorated async functions) |
| Env vars → typed config | `src/mcp_searxng/config.py` (`Settings` class fields) |
| Upstream HTTP calls | `src/mcp_searxng/searxng_client.py` |
| Auth enforcement | `src/mcp_searxng/server.py` (`BearerAuthMiddleware.dispatch`) |
| ASGI app assembly | `src/mcp_searxng/server.py` (`build_app()`) |
| Process entry point | `src/mcp_searxng/__main__.py` (`main()`) |
| Default category allowlist | `src/mcp_searxng/server.py` (`Category = Literal[...]`) |
| `/healthz` auth bypass | `src/mcp_searxng/server.py` (`BearerAuthMiddleware.dispatch` first line) |
| Docker healthcheck | `docker-compose.yml` (inline Python one-liner hitting `/healthz`) |
| Ruff config | `pyproject.toml` (`[tool.ruff]`, `[tool.ruff.lint]`) |
| Console script | `pyproject.toml` (`[project.scripts]` → `mcp_searxng.__main__:main`) |

## Naming Conventions

**Modules:** `snake_case` (`searxng_client.py`, not `SearXNGClient.py`).

**Classes:** `PascalCase` with domain-accurate casing preserved:
- `Settings`
- `SearXNGClient` (SearXNG capitalization honored — not `SearxngClient`)
- `BearerAuthMiddleware`

**Functions:** `snake_case`, async-by-default for anything that does I/O.

**Tools (MCP):** lowercase `snake_case` — the decorated function name becomes the tool name clients see (`search`, `list_engines`).

**Module-level constants:** `PascalCase` for type aliases (`Category = Literal[...]`), `snake_case` for singletons (`settings`, `client`, `mcp`, `logger`).

**Env vars:** `UPPER_SNAKE_CASE` with a domain prefix (`SEARXNG_*` for upstream, `MCP_*` for this server). `pydantic-settings` matches them case-insensitively to snake_case field names.

## Import Boundaries

One-way dependency flow inside the package:

```
__main__.py
    └── server.py
            ├── config.py
            └── searxng_client.py
                    └── config.py
```

- `config.py` has no intra-package imports — it is the root of the dependency graph.
- `searxng_client.py` imports only from `config.py`.
- `server.py` imports from both `config.py` and `searxng_client.py`.
- `__main__.py` imports from `server.py` (for `build_app` and `settings`).

**There is no circular risk** because the package is a strict DAG. Never add an import from `config.py` back up to `server.py` — keep config a pure leaf.

## Module-Load Side Effects

**Important:** Importing `src/mcp_searxng/server.py` has side effects:

1. `settings = Settings()` — reads env + `.env`, raises `ValidationError` if required fields missing (`SEARXNG_BASE_URL`, `MCP_API_KEY`).
2. `client = SearXNGClient(settings)` — constructs the `httpx.AsyncClient` (no network I/O yet, but the client object exists).
3. `mcp = FastMCP(...)` — creates the FastMCP instance.
4. `@mcp.tool()` decorators on `search` and `list_engines` run at import time, registering the tools.

This means:
- Any test or tool that imports `server` must have a valid environment (or mock `Settings`).
- Tool registration is not an explicit "register" call anywhere — it is a decorator side effect. Grepping for `mcp.tool` finds the registrations.

## Entry Points

| How it's invoked | What runs |
|------------------|-----------|
| `python -m mcp_searxng` | `src/mcp_searxng/__main__.py::main()` → uvicorn runs `build_app()` |
| `mcp-searxng` console script | Same as above, via `[project.scripts]` in `pyproject.toml` |
| `docker compose up` | Container `CMD ["python", "-m", "mcp_searxng"]` in `Dockerfile` |
| `uv run python -m mcp_searxng` | Local dev path documented in `README.md` and `CLAUDE.md` |

## What's NOT Here

The absence of these directories is intentional and informative:

- **`tests/`** — No test suite yet. Documented in `CLAUDE.md` ("There is no automated test suite yet"). High-priority gap.
- **`docs/`** — All docs live at the repo root (README, CLAUDE, CONTRIBUTING). Don't invent a `docs/` folder for a four-file package.
- **`scripts/`** — No helper scripts; `docker compose` and `uv` cover the operational surface.
- **`migrations/`** — No database, no migrations.
- **`static/`, `templates/`** — No HTML surface; the server only speaks MCP Streamable HTTP and returns JSON.
- **`ci/`, `.github/workflows/`** — No CI pipeline committed yet.
- **`uv.lock`** — Lockfile not committed; `uv sync` regenerates on demand (flag as a possible tightening target).

---

*Structure analysis: 2026-04-09*
