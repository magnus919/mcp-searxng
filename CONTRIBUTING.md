# Contributing to mcp-searxng

Thanks for your interest in contributing. This project is a small, focused MCP server exposing the SearXNG search API, and contributions of any size -- bug reports, docs fixes, new features -- are welcome.

## Code of conduct

Be kind, be constructive, assume good faith. Disagreements are fine; personal attacks are not. If something feels off, reach out to a maintainer.

## Ways to contribute

- **Report a bug.** Open a GitHub issue. Include what you did, what happened, what you expected, your environment (OS, Docker version, Python version), and any relevant logs.
- **Suggest a feature.** Open a GitHub issue describing the problem you're trying to solve. Feature discussions go best when they start from the use case rather than a specific implementation.
- **Improve the docs.** Fixes to `README.md`, `CLAUDE.md`, `.env.example`, and code comments are as welcome as code changes.
- **Submit a patch.** See below.

## Making a change

1. **Fork the repository** and create a feature branch off `main`:

   ```bash
   git checkout -b my-feature
   ```

2. **Set up your environment.** You need Python 3.12+ and [uv](https://github.com/astral-sh/uv):

   ```bash
   uv sync
   cp .env.example .env
   # Fill in SEARXNG_BASE_URL and MCP_API_KEY at minimum.
   ```

3. **Make your change.** Keep it focused -- one concern per pull request. If you spot an unrelated issue along the way, prefer a separate PR for it.

4. **Run the checks:**

   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run pytest -x
   ```

5. **Optionally verify with Docker:**

   ```bash
   docker compose up -d --build
   curl http://localhost:8000/healthz
   docker compose down
   ```

6. **Commit** with a clear message in imperative mood ("Add timeout handling", not "Added timeout handling"). For non-trivial changes, explain the *why* in the commit body.

7. **Open a pull request.** Describe what changed and why, and link any related issues.

## Pull request expectations

- PRs must pass CI (lint, format, tests, Docker build).
- Keep diffs focused. Avoid drive-by refactors in feature PRs.
- Update documentation (`README.md`, `CLAUDE.md`, `.env.example`) when behavior or configuration changes.
- Be responsive to review feedback. We try to review quickly and appreciate the same in return.

## Project layout

```
src/mcp_searxng/
+-- config.py          # pydantic-settings, env loading
+-- logging.py         # structlog configuration
+-- searxng_client.py  # httpx wrapper around /search and /config
+-- server.py          # FastMCP tools + pure ASGI middleware stack
+-- __main__.py        # entry point (HTTP and stdio)
```

The project has 95+ automated tests covering middleware, auth, rate limiting, tool registration, client behavior, logging, and configuration. Run them with `uv run pytest -x`.

See [CLAUDE.md](CLAUDE.md) for a deeper architectural walkthrough.

## Licensing of contributions

By submitting a pull request, you agree that your contribution will be licensed under the Apache License 2.0, the same license covering this project. See [LICENSE.md](LICENSE.md).

## Questions?

Open a GitHub issue with the `question` label, or start a discussion on the repository. If you're not sure whether something is a bug, a feature request, or a question, open an issue anyway -- we'll figure it out together.
