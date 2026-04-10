# Pitfalls Research

**Domain:** Production-hardening a FastMCP + SearXNG proxy for public OSS release (GHCR, multi-arch, bundled compose)
**Researched:** 2026-04-09
**Overall confidence:** HIGH (most pitfalls anchored to official docs, GitHub issue trackers, or MCP spec text)

---

## Scope Note

The codebase map's `CONCERNS.md` already enumerates the obvious gaps (no tests, no CI, static `/healthz`, no retries, no structured logs, no `uv.lock`, raw query logging, etc.). **This file does not repeat those.** It covers the *non-obvious* traps a first-time OSS publisher will hit when going from single-commit prototype to a trusted `ghcr.io/magnus919/mcp-searxng` image that other operators deploy.

Every pitfall below is specific to this exact stack: `mcp[cli]>=1.2.0` FastMCP + Starlette + httpx + Docker Compose + GHCR + bundled SearXNG.

---

## Critical Pitfalls

### Pitfall 1: MCP Streamable HTTP spec REQUIRES Origin validation — current middleware doesn't do it

**What goes wrong:**
The MCP 2025-03-26 Streamable HTTP spec contains a "Security Warning" section with three MUST/SHOULD requirements:

> 1. Servers **MUST** validate the `Origin` header on all incoming connections to prevent DNS rebinding attacks
> 2. When running locally, servers **SHOULD** bind only to localhost (127.0.0.1) rather than all network interfaces
> 3. Servers **SHOULD** implement proper authentication for all connections

The current `BearerAuthMiddleware` checks only `Authorization`. It does not check `Origin`. A browser on a public internet site can DNS-rebind to a victim's LAN IP and issue requests to the MCP server. Because MCP tools POST JSON with `application/json` and a custom header (`Mcp-Session-Id`), CORS preflight *usually* blocks them — but attackers can construct requests that don't trigger preflight (simple content-type fetches), and any misconfiguration of the upstream reverse proxy (adding `Access-Control-Allow-Origin: *`) opens the door. Bearer auth does not save you: DNS rebinding targets the user's own session from a malicious origin, and in the rebinding victim's case a "known good" token may already be present (e.g., stored by another local tool in the browser's password manager).

This project's README tells users to run it on a LAN — exactly the scenario DNS rebinding attacks target.

**Why it happens:**
Docs for the `mcp[cli]` Python SDK don't surface this; example code in tutorials rarely adds Origin checking; `BaseHTTPMiddleware` boilerplate stops at `Authorization`. The security warning lives in the spec, not the SDK README, so first-time implementers skip it.

**Warning signs:**
- MCP Inspector or any client connects fine but `curl -H "Origin: https://evil.example" ...` also succeeds without a 403
- No unit test asserting that an unexpected `Origin` value returns 403
- Documentation doesn't mention an `MCP_ALLOWED_ORIGINS` env var

**Prevention strategy:**
1. Add an `MCP_ALLOWED_ORIGINS` setting (comma-separated, default: empty → reject all cross-origin requests; special value `*` only for operators who understand the risk).
2. In the middleware, after the bearer check, if the request has an `Origin` header that is not in the allowlist, return 403.
3. Requests without an `Origin` header at all are safe (same-origin or non-browser clients like Claude Desktop's stdio proxy or a Python script). Don't require `Origin` presence; only validate if present.
4. Document the `MCP_ALLOWED_ORIGINS=http://127.0.0.1,http://localhost` minimum setting in README for LAN use.
5. Add a test in `test_auth_middleware.py` for `Origin` mismatch → 403.

**Phase to address:** Security hardening phase (before GHCR publish). This is a spec-MUST and a public-OSS posture issue.

**Confidence:** HIGH — spec text is unambiguous; the SDK doesn't enforce it for you.

---

### Pitfall 2: `BaseHTTPMiddleware` is being deprecated and has known bugs with streaming responses — which Streamable HTTP uses

**What goes wrong:**
The current `BearerAuthMiddleware` subclasses `starlette.middleware.base.BaseHTTPMiddleware`. The Starlette maintainers have an open issue (`Kludex/starlette#1678`) titled "Deprecating BaseHTTPMiddleware" with documented fundamental architectural problems:

1. **Streaming response memory blowup:** `BaseHTTPMiddleware` uses an unbounded `asyncio.Queue` to buffer chunks between the wrapped app and the client. When the client is slow, the queue grows without backpressure and OOMs the process. This is relevant here because Streamable HTTP *can* upgrade to SSE-over-POST for long-running tool calls — exactly the streaming path that triggers the bug.
2. **Background tasks cancelled:** Any `BackgroundTask` attached to a response is cancelled by `BaseHTTPMiddleware`'s task group before it runs. MCP's session manager uses background tasks for notifications.
3. **Exceptions swallowed:** Errors raised by the wrapped app after the response starts are re-raised in a way that the ASGI server's logging can't reach; silent failures.
4. **Context variables don't propagate correctly:** Any structured-logging correlation-ID scheme that relies on `contextvars` (which you're planning for structured logging) may leak or return wrong values.

**Why it happens:**
`BaseHTTPMiddleware` is the "obvious" middleware pattern in Starlette tutorials — it gives you `Request`/`Response` objects instead of raw `(scope, receive, send)`. Every blog post on "add bearer auth to Starlette" uses it. The fundamental issues were discovered later and are scattered across multiple issues (`#919`, `#1012`, `#2093`, `#2688`). First-time implementers never find these issues.

**Warning signs:**
- Container memory grows unboundedly when a client with a slow link calls a long tool
- Intermittent 500s under load that don't appear in logs
- Any background-task-related feature (notifications, audit logs posted async) silently doesn't run

**Prevention strategy:**
Rewrite `BearerAuthMiddleware` as a **pure ASGI middleware** — no `BaseHTTPMiddleware` subclass:

```python
class BearerAuthMiddleware:
    def __init__(self, app, api_key: str, allowed_origins: set[str]) -> None:
        self.app = app
        self._expected = f"Bearer {api_key}"
        self._expected_lower = f"bearer {api_key}"  # see Pitfall 4
        self._allowed_origins = allowed_origins

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            # Pass through lifespan, websocket, etc.
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope["headers"]}
        path = scope["path"]

        if path == "/healthz":
            # ... build and send 200 JSON via raw ASGI ...
            return

        # Origin check (Pitfall 1)
        origin = headers.get("origin")
        if origin and origin not in self._allowed_origins:
            await self._send_error(send, 403, "forbidden")
            return

        # Bearer check (case-insensitive scheme — Pitfall 4)
        auth = headers.get("authorization", "")
        if not self._compare(auth):
            await self._send_error(send, 401, "unauthorized",
                                    extra={"www-authenticate": "Bearer"})
            return

        await self.app(scope, receive, send)
```

This avoids all four `BaseHTTPMiddleware` bugs because it never buffers the response, never wraps the app in a task group, and never touches `Request`/`Response` objects.

**Phase to address:** Hardening phase, before tests are written (tests should target the pure-ASGI middleware so they verify the final form).

**Confidence:** HIGH — Starlette maintainers confirm deprecation and the streaming-queue bug is documented in the source.

---

### Pitfall 3: FastMCP lifespan does not run on startup for `streamable_http_app()` — `SearXNGClient.aclose()` wiring via lifespan will silently not run

**What goes wrong:**
There's an open P0 bug in the official MCP Python SDK (`modelcontextprotocol/python-sdk#1300`): **"Lifespan does not execute on startup streamable-http"**. Confirmed in v1.13.1 through v1.18.0 (as of early 2026). When you wire graceful shutdown via a Starlette `lifespan` handler the way `CONCERNS.md` suggests, the startup hook won't fire until the *first* client connects — and if you put initialization logic there, it doesn't run during server boot. Worse, the *shutdown* side also has edge-case bugs (`#1304` — `stateless_http=True` makes lifespan enter/exit on every request).

Your specific planned use of lifespan: call `client.aclose()` on shutdown so httpx connections drain cleanly. This is what the bug bites: if lifespan shutdown doesn't fire reliably, `aclose()` doesn't run and you're back to GC-on-exit — the thing you were trying to fix.

**Why it happens:**
The official SDK's `streamable_http_app()` returns a Starlette app whose lifespan is the FastMCP session manager's lifespan, not the user's custom one. Custom lifespans either don't chain correctly or are ignored depending on how you attach them.

**Warning signs:**
- Startup logs don't show "httpx client initialized" or whatever you add in the `@asynccontextmanager` entrypoint
- Shutdown logs don't show "httpx client closed"; uvicorn warns about leaked connections
- Integration test that asserts lifespan startup ran fails because the lifespan only runs after the first request

**Prevention strategy:**
Two options, in order of preference:

1. **Wire shutdown at the uvicorn level, not FastMCP.** In `__main__.py`, use `uvicorn`'s server signals directly:
   ```python
   server = uvicorn.Server(config)
   try:
       await server.serve()
   finally:
       await client.aclose()
   ```
   This is a bypass of the FastMCP lifespan story and works reliably. Document the choice in `CONVENTIONS.md`.

2. **If you must use a Starlette lifespan for extensibility**, test it with a dedicated integration test that:
   - boots the app via `httpx.AsyncClient(transport=httpx.ASGITransport(app=...))`
   - asserts your startup hook fired *before* the first request
   - If this test fails on your installed `mcp[cli]` version, you know you hit the bug; fall back to option 1.

3. **Pin `mcp[cli]`** in `uv.lock` to a specific version you've actually tested. Don't upgrade blindly — this bug has existed across versions.

4. **Never use `stateless_http=True`** and then rely on lifespan for anything; bug `#1304` means lifespan runs per request in that mode.

**Phase to address:** Hardening phase (graceful shutdown implementation). This is the exact problem the feature is meant to solve.

**Confidence:** HIGH — multiple open GitHub issues on the official SDK confirm the bug is live in current versions.

---

### Pitfall 4: `secrets.compare_digest("Bearer X", "bearer X") == False` — RFC 7235 says the scheme name is case-insensitive

**What goes wrong:**
The current middleware builds `self._expected = f"Bearer {api_key}"` and compares with `secrets.compare_digest`. `compare_digest` is case-sensitive (as it should be — it's a constant-time memcmp). But RFC 7235 §2.1 says the auth-scheme name ("Bearer", "Basic", etc.) is **case-insensitive**. Well-behaved clients send `Bearer <token>`, but legitimate clients send `bearer <token>` (observed from some OAuth libraries and proxies that normalize headers to lowercase). They will be rejected as 401.

This is a rare-but-real interoperability bug. For a public MCP server that needs to work with a variety of clients (Claude Desktop stdio-proxy, Cline, Continue, MCP Inspector, custom Python), you don't want to be the one implementation that rejects lowercase.

**Why it happens:**
The single-line assignment `self._expected = f"Bearer {api_key}"` looks "correct enough" and `compare_digest` advertises itself as the right tool. The RFC subtlety is buried in the spec.

**Warning signs:**
- Any issue report that says "my client sends auth fine but your server rejects it"
- A test that sends `bearer <key>` (lowercase) and expects 200 is missing
- Your test suite only covers `Bearer` (capitalized) even though the header name is normalized lowercase by Starlette

**Prevention strategy:**
Split the header into scheme and token at the first space, lowercase the scheme, and `compare_digest` only the token portion:

```python
auth = headers.get("authorization", "")
scheme, _, token = auth.partition(" ")
if scheme.lower() != "bearer":
    return unauthorized()
if not secrets.compare_digest(token, self._api_key):
    return unauthorized()
```

Add tests for both `Bearer <key>` and `bearer <key>`; also `BEARER <key>`.

**Phase to address:** Hardening phase alongside the pure-ASGI middleware rewrite (Pitfall 2).

**Confidence:** HIGH — RFC 7235 is explicit; real-world OAuth libraries do emit lowercase.

---

### Pitfall 5: SearXNG disables JSON format by default — a bundled compose will ship broken out of the box

**What goes wrong:**
SearXNG's `settings.yml` default has `search.formats: [html]`. When an operator runs your bundled `docker compose up` and the MCP server calls `GET /search?q=...&format=json`, **SearXNG returns 403 Forbidden**. Your tool errors. The operator's first experience is a failed search with no obvious root cause. They will blame the MCP server, not SearXNG — because the MCP server is what they installed.

Every SearXNG-docker bundle that "just works" ships a pre-configured `settings.yml` with:

```yaml
search:
  formats:
    - html
    - json
```

Miss this one line and the whole stack is dead on arrival.

**Why it happens:**
SearXNG's default is `html-only` because most public instances don't want scrapers hitting their JSON API. The official `searxng/searxng-docker` repo has a `settings.yml` template but it's not what pulls in when you just run `docker run searxng/searxng`. Bundle authors frequently miss it.

**Warning signs:**
- Your compose works on your machine because your SearXNG already has `json` in `formats` from a prior setup
- `curl -s "http://searxng:8080/search?q=test&format=json"` returns HTML or a 403
- A fresh clone + `docker compose up` + calling the MCP `search` tool returns an HTTP 403 error

**Prevention strategy:**
1. Ship a `searxng/settings.yml` file in the repo at `./searxng/settings.yml` (or similar).
2. Bind-mount it into the SearXNG container in `docker-compose.yml`: `./searxng/settings.yml:/etc/searxng/settings.yml:ro`.
3. In that settings file, set:
   ```yaml
   search:
     formats:
       - html
       - json
   server:
     secret_key: "${SEARXNG_SECRET_KEY}"   # see Pitfall 6
     limiter: false                          # see Pitfall 7
     public_instance: false
   ```
4. Add a CI smoke test: `docker compose up -d`, wait for health, `curl` the JSON endpoint, assert 200.
5. Document the bind-mount in README so users know what they're getting.

**Phase to address:** Bundled-compose phase. This is the "out-of-the-box works" acceptance criterion.

**Confidence:** HIGH — SearXNG docs are explicit; multiple GitHub issues confirm the failure mode.

---

### Pitfall 6: SearXNG refuses to start with the default `secret_key: "ultrasecretkey"`

**What goes wrong:**
The SearXNG docker image's `settings.yml` has a default `server.secret_key: ultrasecretkey`. If you ship that verbatim, SearXNG logs the error `"server.secret_key is not changed. Please use something else instead of ultrasecretkey"` and **refuses to start**. Your bundled compose is immediately broken — your MCP server boots fine, the healthcheck you added for it even says OK, but SearXNG is stuck in a restart loop.

**Why it happens:**
SearXNG deliberately hard-codes the refusal because accidentally running in production with the default key is a real-world footgun (session tokens signed with the default key are forgeable). It's an intentional tripwire.

**Warning signs:**
- `docker compose logs searxng` shows "secret_key is not changed"
- SearXNG container in `Restarting` state forever
- Your MCP container is "healthy" but every tool call fails with connection errors to the upstream

**Prevention strategy:**
1. Add `SEARXNG_SECRET_KEY` to `.env.example` with a comment: `# REQUIRED. Generate with: openssl rand -hex 32`
2. Reference it in `./searxng/settings.yml` as `server.secret_key: "${SEARXNG_SECRET_KEY}"`
3. In `docker-compose.yml`, pass `SEARXNG_SECRET_KEY` via the `environment:` block to the searxng service AND use `envsubst` or the SearXNG image's built-in template handling — check which, because `settings.yml` historically did NOT do env var substitution without explicit support.
4. **Alternative (safer):** Generate the key on first run via a startup script that sed-replaces `ultrasecretkey` with `$(openssl rand -hex 32)` in a user-writable mount of `settings.yml`. This is what `searxng/searxng-docker` does.
5. Add a "first-run" README section explaining the key generation step explicitly. Do NOT rely on users reading the SearXNG docs.
6. CI smoke test must include "fresh clone, generate key, `docker compose up`, assert healthy".

**Phase to address:** Bundled-compose phase.

**Confidence:** HIGH — confirmed in SearXNG source and multiple community threads.

---

### Pitfall 7: SearXNG's own limiter will rate-limit your MCP server under test, not attackers

**What goes wrong:**
SearXNG's `limiter.toml` has bot-detection heuristics that classify requests without an `Accept: text/html` header, without a browser-like User-Agent, without an HTML-looking `Referer`, and without fetching the `/client<token>.css` link-token asset as bot traffic. Your MCP server sends `User-Agent: mcp-searxng/0.1` and `Accept: application/json` — **that's the textbook "bot" signature**. In a bundled compose where SearXNG's limiter is enabled (which the `searxng/searxng-docker` default turns on!), your MCP server itself will get blocked with `429` after a handful of requests, and your tests or your users will see "SearxngEngine: too many requests".

Worse, the limiter requires Valkey/Redis in the bundled compose to work at all — and if Valkey is missing, the limiter may default to allowing everything or crashing depending on version.

**Why it happens:**
SearXNG's limiter is designed to protect a *public web UI* from abusive scrapers. Your MCP server is, from SearXNG's point of view, exactly an abusive scraper. The limiter has no concept of "this is a trusted internal client".

**Warning signs:**
- After ~3-5 tool calls in quick succession, you start getting `httpx.HTTPStatusError: 429` from upstream
- SearXNG logs show `botdetection.limiter` rejecting requests
- Tests that hit the upstream serially pass but tests that fire a dozen queries fail

**Prevention strategy:**
1. In your bundled `./searxng/settings.yml`, set `server.limiter: false` **and** `server.public_instance: false`. This disables the limiter entirely because the only client is your MCP server on an internal Docker network.
2. In your rate-limiting phase (planned in `PROJECT.md`), put the rate limit at your *MCP layer* (per MCP client IP), not rely on SearXNG. You own rate-limiting in this stack.
3. Do NOT ship a Valkey service in the bundled compose if you're disabling the limiter. One less moving part.
4. In README, document clearly: "This compose disables SearXNG's built-in limiter. Do not expose the SearXNG container on a public IP." Make it a warning block.
5. If someone wants to run this compose in a setup where SearXNG is also exposed publicly (adding their own reverse proxy), document that they need to enable the limiter manually AND configure `trusted_proxies` to include the MCP container's internal IP so the MCP traffic isn't rate-limited.

**Phase to address:** Bundled-compose phase.

**Confidence:** HIGH — SearXNG limiter docs and multiple "SearXNG is blocking me" issue threads confirm this happens.

---

### Pitfall 8: `httpx.AsyncClient` constructed at module import time breaks under pytest-asyncio and can leak across event loops

**What goes wrong:**
Current code in `server.py`:
```python
settings = Settings()
client = SearXNGClient(settings)  # httpx.AsyncClient constructed here
```

This runs at module import. `httpx.AsyncClient()` is *allowed* to be constructed without a running event loop (no immediate connection happens), but its internal connection pool state gets bound to the first event loop that sends a request. In production under uvicorn, that's fine — uvicorn starts one loop and everything uses it.

But in tests, pytest-asyncio's default is **function-scoped event loops**: every test gets a fresh loop. The first test that imports `mcp_searxng.server` binds `client._client` to that test's loop; the second test's loop then tries to reuse those connections and errors with `RuntimeError: Event loop is closed`. This is a well-documented httpx footgun (`encode/httpx#2058`, `#2489`, `#2959`, `#3163`).

Related trap: if you `importlib.reload(server)` between tests to "reset" the module, you get multiple `FastMCP` instances with the same name registered in the same process, which FastMCP does not handle cleanly.

**Why it happens:**
Module-level state is the idiomatic FastMCP pattern (`@mcp.tool()` decorators need `mcp` at import time). But combining it with a network client that holds event-loop-bound state is a trap.

**Warning signs:**
- First test passes, second test errors with `RuntimeError: Event loop is closed` or `anyio.ClosedResourceError`
- Tests pass in isolation (`-k test_one`) but fail in full suite
- CI is flaky only when many tests run together

**Prevention strategy:**
1. **Separate the "create the client" step from "use the client".** Make `client` module-level but `None` by default, and initialize it either:
   - In a `build_app()` helper called by `__main__.py` for production,
   - In a pytest fixture for tests.
   ```python
   # server.py
   client: SearXNGClient | None = None

   def init_client(settings: Settings) -> SearXNGClient:
       global client
       client = SearXNGClient(settings)
       return client

   @mcp.tool()
   async def search(...):
       assert client is not None, "call init_client() first"
       return await client.search(...)
   ```

2. **Use function-scoped event loops in tests** (pytest-asyncio default) AND a function-scoped `client` fixture. Do NOT use session-scoped clients.

3. **For the `respx` mock fixture**, scope it the same as the client. If you use session-scoped respx, you'll need `respx.fixtures.session_event_loop` — but don't do that unless you have a reason; function scope is simpler.

4. **Test this pitfall explicitly.** Write `test_many_search_calls_do_not_leak.py` that runs ~20 searches in separate tests; if you refactored correctly, they all pass.

**Phase to address:** Testing phase (first thing, before any other tests land).

**Confidence:** HIGH — httpx issue tracker has multiple confirmations of this exact failure mode.

---

### Pitfall 9: QEMU cross-arch Python builds on the default `ubuntu-latest` free runner are prohibitively slow — but `ubuntu-24.04-arm` is free for public repos now

**What goes wrong:**
The "obvious" multi-arch build on GitHub Actions is:
```yaml
- uses: docker/setup-qemu-action@v3
- uses: docker/setup-buildx-action@v3
- uses: docker/build-push-action@v5
  with:
    platforms: linux/amd64,linux/arm64
```

This emulates `arm64` on an `amd64` runner via QEMU. For a pure-Python project that's just copying files, this is ~2x slower. For a Python project that needs to compile any C extension (cryptography, pydantic-core in some versions, pyyaml's C accelerators, etc.), QEMU userspace emulation of `cffi`/`cryptography` compile steps is **10-30x slower** — builds routinely hit the 6-hour GitHub Actions job timeout and get killed. Even when they don't time out, they waste free-tier minutes and burn goodwill with contributors whose PRs take 45+ minutes.

**Why it happens:**
QEMU emulates instructions one-at-a-time. Python startup + wheel compilation + import time all pay the emulation tax. Copy-paste-from-tutorial Dockerfiles don't realize how bad this gets for Python. For pre-compiled wheels (PEP 600 manylinux), it's fine — but the moment you hit a source-only dependency, it falls off a cliff.

**Prevention strategy:**
As of 2025-08-07, **GitHub Actions has generally-available free `ubuntu-24.04-arm` runners for public repos** (`linux/arm64` Cobalt 100). Use native runners in a build matrix, not QEMU:

```yaml
jobs:
  build:
    strategy:
      fail-fast: false
      matrix:
        include:
          - platform: linux/amd64
            runner: ubuntu-24.04
          - platform: linux/arm64
            runner: ubuntu-24.04-arm
    runs-on: ${{ matrix.runner }}
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      # No setup-qemu-action needed.
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - uses: docker/build-push-action@v6
        with:
          platforms: ${{ matrix.platform }}
          outputs: type=image,name=ghcr.io/magnus919/mcp-searxng,push-by-digest=true,name-canonical=true,push=true
          # ...

  merge:
    needs: build
    runs-on: ubuntu-24.04
    steps:
      # Use docker/metadata-action + `docker buildx imagetools create` to
      # stitch the per-arch digests into a single multi-arch manifest list.
```

Benefits:
- ~10x faster arm64 builds (native execution).
- No QEMU setup cost.
- No risk of wheel cross-compile failures.
- Each job is independent, so an amd64-only flake doesn't kill the arm64 build.

**Warning signs:**
- Your first attempt at a multi-arch workflow takes >20 minutes.
- arm64 step takes 10x longer than amd64 step in the same workflow.
- Any time a dependency changes, the build loses its BuildKit cache and re-compiles.

**Phase to address:** Publishing / CI phase.

**Confidence:** HIGH — GitHub's own changelog confirms free arm64 runners, and the slowness of QEMU Python builds is well-documented.

---

### Pitfall 10: The name `mcp-searxng` is already taken by another (TypeScript) MCP server for SearXNG

**What goes wrong:**
`ihor-sokoliuk/mcp-searxng` is a TypeScript MCP server for SearXNG published to Docker Hub as `isokoliuk/mcp-searxng:latest`. It was created in December 2024 — over a year before your v1 publish. There's also `mcp-searxng` on PyPI (a *third* project), `searxng-mcp`, `mcp-server-searxng`, and `searxng-simple-mcp`. "mcp-searxng" is a crowded namespace.

Consequences for a first-time publisher:
- Users googling "mcp-searxng" will find the TypeScript one first and land on its README. Your project's discoverability is hobbled.
- Bug reports and feature requests for "mcp-searxng" are ambiguous — you'll get issues that are actually about the other project.
- If you ever tried to publish a Python package named `mcp-searxng` to PyPI, the name is already claimed.
- Your Docker image name `ghcr.io/magnus919/mcp-searxng` is fine because GHCR is namespaced under `magnus919`, but users who `docker pull mcp-searxng` (without namespace) will get the other one from Docker Hub.

**Why it happens:**
First-time OSS publishers pick names based on "what does it do" (`mcp-searxng` = "mcp for searxng") without searching the namespace first. SearXNG + MCP is an obvious combo that several people have independently had.

**Warning signs:**
- `pip index versions mcp-searxng` returns an existing package (not yours)
- `docker pull mcp-searxng` pulls the wrong image
- Google search for "mcp-searxng" shows someone else's README

**Prevention strategy:**
1. **Decide deliberately:** either
   - **(a) Keep `mcp-searxng`** as the project name, accepting the namespace clash, but *never* publish to PyPI (GHCR is unique by user, so you're fine there), and add a **prominent "Not affiliated with other mcp-searxng projects"** note in the README linking the other known projects with honest comparisons.
   - **(b) Rename** to something distinctive: `mcp-searxng-py`, `searxng-mcp-server`, `mcp-searxng-http`, `magnus-mcp-searxng` — search each candidate on PyPI, GitHub, Docker Hub, and npm before committing.
2. The owner's name is Magnus; the repo URL is `magnus919/mcp-searxng`. Acknowledge the collision in the README's intro paragraph; it's professional and avoids future confusion.
3. Do a final namespace scan before the v1 tag. Document the alternatives in the README's "Related projects" section.

**Phase to address:** Publishing phase — before the first `git tag v0.1.0`. Rename decision needs to happen before any URL, package, or image is ever published, because rename after publish is much harder.

**Confidence:** HIGH — other projects exist and are findable in seconds.

---

### Pitfall 11: `host="0.0.0.0"` + no Origin check + LAN deployment = DNS rebinding exposure to a publicly-browsable victim

**What goes wrong:**
This is Pitfall 1 + `CONCERNS.md` 🟢 item ("host='0.0.0.0' default leaks outside Docker") combined. Neither alone is critical; together they are. Scenario: a user runs `docker compose up` on their laptop/NAS, their LAN is `192.168.1.0/24`, the MCP server binds to `0.0.0.0:8000`. They browse to a malicious website while the MCP server is running. The malicious site does DNS rebinding: first resolves `evil.example` to a public IP to deliver JS, then rebinds to `192.168.1.5` (the MCP server's LAN IP). The JS runs with `Origin: https://evil.example`, fetches `http://192.168.1.5:8000/mcp`, the browser sends the request because simple-POST CORS is permissive for `application/json` + custom headers only after preflight — but `POST application/json` is often *allowed*. The server has no Origin check. If the user ever pasted their bearer token into a local bookmarklet or tool that persisted it in any browser-accessible storage, it now leaks to the attacker along with the tool output.

Even without a token leak, the attacker can enumerate engines, probe reachability, and fingerprint the setup.

**Why it happens:**
Docker tutorials universally default to `0.0.0.0`. "It's behind a bearer token so it's fine" is the standard first-time reasoning. DNS rebinding is the exception that invalidates that reasoning.

**Warning signs:**
- No CORS configuration in the code
- No Origin header validation
- Default `MCP_HOST=0.0.0.0` in `.env.example` without a warning comment
- Documentation doesn't explain the threat model

**Prevention strategy:**
- Fix Pitfall 1 (Origin validation) — this alone is 90% of the defense.
- Change the `mcp_host` default in `config.py` to `127.0.0.1`. Docker Compose explicitly overrides via `.env` for the container use case. Outside Docker, local dev stays on localhost by default.
- In README, add a "Threat model" section that explicitly mentions DNS rebinding and tells operators: "Set `MCP_HOST=0.0.0.0` only when running in Docker and combined with `MCP_ALLOWED_ORIGINS` configured for your actual client origins."

**Phase to address:** Hardening phase.

**Confidence:** HIGH — the MCP spec SHOULD explicitly says to bind 127.0.0.1 for local servers.

---

## Moderate Pitfalls

### Pitfall 12: `stateless_http` + `json_response` would simplify everything but changes the client compatibility matrix

**What goes wrong:**
The official FastMCP SDK supports `FastMCP(..., stateless_http=True, json_response=True)`. When enabled:
- No `Mcp-Session-Id` header dance — every request is independent.
- No SSE streaming upgrade — responses are plain JSON.
- No session state in memory → safe across horizontal scale (irrelevant here, single container).
- **Eliminates the BaseHTTPMiddleware streaming-queue bug entirely** because there's no streaming response to stream.
- **Sidesteps the lifespan-startup bug** for graceful shutdown because session manager is never instantiated.

Sounds perfect for a simple search proxy. But: **some MCP clients require SSE** (they expect `Content-Type: text/event-stream` in responses). A client written strictly to the spec will handle both paths (the spec says "The client **MUST** support both these cases"), but real-world clients vary.

**Why it happens:**
The simpler option (`json_response=True`) isn't default, and FastMCP doesn't advertise which clients need which mode.

**Warning signs:**
- MCP Inspector works but Cline doesn't, or vice versa
- Claude Code stdio works (different transport) but Claude Desktop's HTTP proxy doesn't

**Prevention strategy:**
1. Default to `stateless_http=True, json_response=True` for simplicity.
2. Test against MCP Inspector, Claude Code CLI (via stdio), and at least one SSE-expecting client.
3. Add an env var `MCP_STATELESS=true|false` + `MCP_JSON_RESPONSE=true|false` so operators can flip if they hit a compatibility issue.
4. Document the recommendation: "By default this server uses stateless JSON responses, which is simpler and works with most clients. If your client complains about `Content-Type`, set `MCP_JSON_RESPONSE=false`."

**Phase to address:** Hardening phase (architecture decision) + client-compat-testing phase.

**Confidence:** MEDIUM — the mode exists and is documented; compatibility is empirical.

---

### Pitfall 13: stdio transport logging to stdout silently corrupts the protocol

**What goes wrong:**
When you add the opt-in `python -m mcp_searxng --stdio` entry point, you'll share the same `logging.basicConfig` from `__main__.py`. Python's `logging` module's default StreamHandler writes to `sys.stderr`, which is fine — but if any library (`httpx`, `pydantic`, `asyncio` DeprecationWarnings, uvicorn startup messages, a print statement) writes to `sys.stdout`, that text becomes a corrupted JSON-RPC frame. The stdio client (Claude Desktop) sees invalid JSON, throws a parse error, and kills the subprocess. Users see "MCP server crashed" with no useful logs.

This is the #1 MCP server bug as of 2025 — documented by multiple clients including the official MCP Inspector.

**Why it happens:**
The default behavior of many Python libraries includes stdout warnings. Example: importing some modules prints deprecation warnings; `urllib3` sometimes prints SSL warnings; pydantic v1→v2 migration warnings go to stdout in some versions.

**Warning signs:**
- stdio mode works on your laptop but dies on users' machines
- Claude Desktop shows "MCP server exited unexpectedly" with no other log
- `python -m mcp_searxng --stdio 2>/dev/null 1>pipe.log` reveals JSON corruption

**Prevention strategy:**
In the stdio entry point, **explicitly redirect stdout to stderr before any other code runs**:

```python
# __main__.py stdio branch
if args.stdio:
    import sys
    # Python's `print()` and any stray stdout writes go to stderr from here on.
    # The only thing that writes to actual stdout is the MCP SDK's JSON-RPC framer.
    sys.stdout.flush()
    real_stdout = sys.stdout
    sys.stdout = sys.stderr  # redirect stray output
    # Give the MCP stdio transport the ORIGINAL stdout for framing
    # (the SDK normally handles this, but be defensive).
    ...
```

Also:
- Set `logging.basicConfig(stream=sys.stderr, ...)` explicitly. Never default.
- Add `warnings.filterwarnings("ignore")` or route warnings through logging (`logging.captureWarnings(True)`).
- In tests, subprocess the stdio entry point and assert nothing ever appears on stdout except well-framed JSON.

**Phase to address:** stdio-transport phase.

**Confidence:** HIGH — this is the most common MCP stdio bug in the wild.

---

### Pitfall 14: httpx transport-level retries are restricted to connection errors; retrying 5xx on a GET requires tenacity, and retrying anything without idempotency checks is dangerous

**What goes wrong:**
`CONCERNS.md` suggests adding retries on `ConnectError`, `ReadTimeout`, and 5xx. Implementers reach for `httpx.AsyncHTTPTransport(retries=3)` — which only retries **connection errors** (`ConnectError`, `ConnectTimeout`), not `ReadTimeout` and not 5xx responses. This is explicitly documented in httpx, but many tutorials gloss it.

So you reach for `tenacity` with `@retry(retry=retry_if_exception_type(httpx.HTTPStatusError))`. Now you're retrying 4xx too — which you shouldn't — and the retry decorator on a method doesn't know whether the HTTP method was idempotent. GET is idempotent; POST is not. SearXNG's `/search` is a GET, so this is fine for your specific use case — but someone adding a POST-based tool later will inherit the retry and silently break.

Also, retries without jitter create thundering herds if upstream SearXNG is briefly rate-limited.

**Why it happens:**
Easy to reach for `httpx` retries thinking they cover more than they do; easy to reach for `tenacity` without scoping what gets retried.

**Prevention strategy:**
1. **Don't use `httpx.AsyncHTTPTransport(retries=N)`** — too narrow; it gives false confidence.
2. **Use `tenacity` with explicit retry predicates** scoped to the `search()` and `config()` methods, not globally:
   ```python
   @retry(
       retry=retry_if_exception((httpx.ConnectError, httpx.ReadTimeout,
                                  httpx.ReadError, httpx.RemoteProtocolError))
              | retry_if_result(lambda r: r is not None
                                 and r.status_code in {502, 503, 504}),
       wait=wait_random_exponential(multiplier=0.2, max=2.0),
       stop=stop_after_attempt(3),
       reraise=True,
   )
   async def _get(self, path: str, **kw) -> httpx.Response:
       return await self._client.get(path, **kw)
   ```
3. Crucially: **Do not raise_for_status inside the retried function** — you need to inspect the response first so tenacity can decide whether to retry on 5xx. Move `raise_for_status()` to the caller after retries settle.
4. Set `reraise=True` so the final exception is the underlying httpx error, not a `RetryError` that callers can't pattern-match.
5. Add a `SEARXNG_MAX_RETRIES` env var (default 3) so operators can tune.
6. **Document**: this retry scheme assumes GET methods only. If future tools use POST, the retry scheme must be reviewed.
7. Test retries explicitly with respx: inject two 503 responses then a 200, assert the tool returns the 200; inject three 503 responses, assert the tool raises.

**Phase to address:** Hardening phase (retry implementation).

**Confidence:** HIGH — httpx docs are explicit about transport retry scope.

---

### Pitfall 15: Retry + existing 30s timeout = tool call can take 90+ seconds and blow past the MCP client's own timeout

**What goes wrong:**
`SEARXNG_TIMEOUT=30` today. Add 3 retries with exponential backoff (0.2s, 0.4s, 0.8s, 1.6s, 3.2s) and the worst-case cumulative wall time per tool call can approach **90-100 seconds**. MCP clients have their own tool-call timeouts — Claude Desktop defaults to around 60 seconds, some clients are shorter. You'll get "tool call timed out" on the client side even though your server is patiently retrying.

The worst user experience: the client times out, the LLM sees a timeout error, decides to try a different approach — meanwhile your server is *still running* the now-abandoned tool call, holding httpx connections open, and when it finally finishes it logs a successful result nobody cared about.

**Why it happens:**
Timeout layers compound unpredictably. Default timeouts are chosen per-layer without end-to-end modeling.

**Prevention strategy:**
1. Set a **total time budget** per tool call, not just a per-request timeout. Use `asyncio.wait_for(...)` around the whole retry+search flow:
   ```python
   async def search(self, **params):
       return await asyncio.wait_for(
           self._search_with_retries(**params),
           timeout=self._settings.searxng_total_budget,  # e.g. 45s
       )
   ```
2. Reduce the per-request timeout to something saner: `httpx.Timeout(connect=5, read=15, write=5, pool=5)`. A 30-second read timeout is far too generous; real queries complete in 1-3 seconds.
3. Set the total budget **below** the expected client timeout. Default `SEARXNG_TOTAL_BUDGET=30`, `SEARXNG_READ_TIMEOUT=10`, max 2 retries. Worst case: ~30s.
4. Test this: make respx sleep 60s on a response and assert the tool raises `TimeoutError` in ~30s, not 60s.
5. Document in README: "If your MCP client has a short tool timeout, reduce `SEARXNG_TOTAL_BUDGET` accordingly."

**Phase to address:** Hardening phase (timeouts + retries).

**Confidence:** HIGH — this is a well-known distributed-systems footgun.

---

### Pitfall 16: Docker Compose `depends_on: condition: service_healthy` races with MCP server boot ordering

**What goes wrong:**
Your bundled compose will have:
```yaml
services:
  searxng: { ... healthcheck: ... }
  mcp-searxng:
    depends_on:
      searxng:
        condition: service_healthy
```

This waits for SearXNG's healthcheck to pass before booting the MCP server. Good in theory. In practice:
- SearXNG's default healthcheck (in the official image) probes its own HTTP port but may report healthy before the settings.yml reload completes after the first start.
- On slow hosts (Raspberry Pi), SearXNG can take 30-60s to boot; the default `start_period` is 30s; `retries: 3` × `interval: 30s` = 90 seconds before `depends_on` gives up.
- If your MCP server has its own healthcheck that probes `/healthz` immediately (which is what your current docker-compose does), Docker's healthcheck starts BEFORE the upstream is actually reachable, meaning the MCP server is marked healthy while upstream calls fail. Any deep `/readyz` you add later will need to retry-backoff or it'll flap during upstream boot.

**Why it happens:**
Docker healthchecks are independent per-container; compose `depends_on` ordering is not reflective of application-level readiness. Health ordering is a three-way dance: container process up, container healthcheck passes, dependents are signaled. Races happen at the gaps.

**Prevention strategy:**
1. Set explicit `start_period: 60s` (or 120s for ARM devices) on both services. This is the Docker healthcheck grace period during which failures don't count.
2. Use `condition: service_healthy` on the MCP server's `depends_on` block — not `service_started`.
3. Give the SearXNG service a healthcheck that hits `GET /search?q=test&format=json` (ensuring JSON is enabled — Pitfall 5) and asserts HTTP 200. A `/` check is not sufficient.
4. Make the MCP server's `/readyz` deep-check retry-backoff for upstream reachability with a short total budget (e.g., 5 attempts × 1 second), so it doesn't flap on container startup.
5. Test: `docker compose up -d`, loop polling `/readyz` until 200, fail the CI job if it takes >90s.

**Phase to address:** Bundled-compose phase.

**Confidence:** MEDIUM — the specific race depends on host speed and SearXNG version.

---

### Pitfall 17: Reverse proxy in front of MCP server breaks `request.client.host`-based rate limiting

**What goes wrong:**
When your rate-limit phase adds `slowapi` (or similar) to rate-limit per client IP, the default `key_func` is `get_remote_address()`, which returns `request.client.host`. Under uvicorn, that's the TCP peer address. **If users front the MCP server with Caddy/Traefik/Nginx/Cloudflare** (which is the most likely public-LAN deployment), `request.client.host` becomes the *reverse proxy's* IP — not the real client. Rate-limiting then treats all clients as one IP and either:
- Rate-limits the entire world after N requests (if the proxy is one container), or
- Doesn't rate-limit at all per-client (if limits are high).

Uvicorn has a `ProxyHeadersMiddleware` that rewrites `scope["client"]` based on `X-Forwarded-For`, but it must be explicitly enabled (`--proxy-headers`) AND configured with trusted proxy IPs (`--forwarded-allow-ips`). Without `--forwarded-allow-ips`, uvicorn silently ignores the header.

**Why it happens:**
`request.client.host` *looks* like "the client" but it's "the closest peer". Documentation frequently doesn't mention the reverse-proxy case.

**Prevention strategy:**
1. Add `MCP_PROXY_HEADERS=true|false` (default false) and `MCP_FORWARDED_ALLOW_IPS="*"` (default `127.0.0.1`) env vars. Pass them to `uvicorn.run(..., proxy_headers=..., forwarded_allow_ips=...)`.
2. Document in README's reverse-proxy section: "If your MCP server is behind a reverse proxy, set `MCP_PROXY_HEADERS=true` and `MCP_FORWARDED_ALLOW_IPS=<your proxy IP>`. Without these, rate limiting will not work correctly."
3. In `BearerAuthMiddleware`'s audit-log-of-failed-auths (Active requirement), log the *rewritten* `scope["client"]` so proxy headers are respected there too.
4. Test: feed two requests with different `X-Forwarded-For` but the same TCP peer, assert the rate limiter counts them separately.

**Phase to address:** Rate-limiting / hardening phase.

**Confidence:** HIGH — documented uvicorn behavior.

---

### Pitfall 18: respx is easy to get wrong with parameters, base URLs, and list-joined params

**What goes wrong:**
Your `SearXNGClient.search()` joins list params with commas and pins `format=json` before dispatching. When testing with respx, the "obvious" pattern is:

```python
respx_mock.get("http://searxng.test/search", params={"q": "foo", "format": "json"}) \
          .respond(json={"results": []})
```

But respx's `params` matcher requires **all** the listed params to match exactly — including `categories="general,news"` (joined string, not a list). If you pass `params={"categories": ["general", "news"]}`, respx converts that differently than your client does and the mock misses. Test fails with an unexpected "actual request doesn't match any mock" error — except your client also sent `format=json` you didn't list, so the error is ambiguous.

Other respx traps:
- Base URL matching: `respx_mock.get("http://searxng.test/search")` requires the exact base. If your client uses `base_url="http://searxng.test"` (no trailing slash after rstrip), respx gets `GET http://searxng.test/search`, which matches. But if you set `base_url="http://searxng.test/"`, the resulting URL is `http://searxng.test//search` depending on httpx version. This is fragile.
- Async iterator responses: respx supports streaming but the API changed in 0.21. If you test streaming tool output (when you add SSE), the old `yield_bytes` pattern is different from the new `stream=` kwarg.
- `pass_through`: if you forget `assert_all_called=True`, tests can pass without actually hitting the mock.

**Why it happens:**
respx's documentation is thin on matcher semantics; everyone learns by trial and error.

**Prevention strategy:**
1. Use **route-based** matching, not `params=`:
   ```python
   route = respx_mock.route(
       method="GET",
       url__regex=r"http://searxng\.test/search\?.*q=foo.*format=json.*"
   ).mock(return_value=httpx.Response(200, json={"results": []}))
   ```
2. Assert the exact params post-hoc on `route.calls[0].request.url.params`, not via the matcher.
3. Always `assert route.called` at the end of each test.
4. Use `respx_mock(assert_all_called=True, assert_all_mocked=True)` in the fixture.
5. Pin respx to a specific minor version in the dev deps (e.g., `respx>=0.21,<0.22`).
6. Write a `conftest.py` helper that constructs a canned SearXNG JSON response fixture so tests aren't repeating the envelope.

**Phase to address:** Testing phase.

**Confidence:** MEDIUM — respx behavior is consistent but easy to misuse.

---

### Pitfall 19: Tests that boot FastMCP tool registrations leak because `mcp = FastMCP(...)` is module-scoped

**What goes wrong:**
`server.py` creates `mcp = FastMCP(name="mcp-searxng", ...)` at module import, and `@mcp.tool()` registers decorators as side effects of import. Tests that `import mcp_searxng.server` inherit this global. If you try `importlib.reload(server)` to "reset" between tests — which is what some tutorials show — you get:
- Two FastMCP instances with the same name, which may conflict depending on SDK version.
- Lingering registered tools from the first import (decorator registration is idempotent per-decoration, but the first import's tool objects are still alive).
- `Settings()` re-read from the environment — tests that monkey-patch env vars before reload see the new values, but tests that forgot to reload see the cached `settings`.

Worse: some tests will want to construct a *fresh* `FastMCP` with a dummy config to test auth without loading the real `SearXNGClient`. They can't, because `server.py` loads `Settings()` at import time and blows up if `MCP_API_KEY` isn't set — meaning even the test *collection* phase fails if the env isn't set.

**Why it happens:**
The module-level side effect pattern is idiomatic for FastMCP. It doesn't play well with pytest's module-caching + env-var isolation model.

**Warning signs:**
- `ImportError` or `ValidationError` during `pytest --collect-only` — meaning tests can't even be discovered without env vars set
- Tests need a setup hook to set env vars *before* pytest's collection runs (which is a red flag)

**Prevention strategy:**
1. Add `conftest.py` at the top of `tests/` that sets required env vars via `os.environ` BEFORE any test module imports:
   ```python
   # tests/conftest.py — must execute before test modules are imported
   import os
   os.environ.setdefault("SEARXNG_BASE_URL", "http://searxng.test")
   os.environ.setdefault("MCP_API_KEY", "test-key-do-not-use-in-prod")
   ```
2. **Or**, refactor `server.py` so the module-level `settings`/`client`/`mcp` objects are inside `build_app(settings=None)` and the `@mcp.tool()` decorators are applied to a factory-returned instance. This is more invasive but cleaner. It requires finding a way to still register tools at import time for production — one option: define tools as module-level async functions, and register them programmatically in `build_app()` via `mcp.add_tool(search)` instead of decorator. The CLAUDE.md convention allows this; just update it.
3. For the auth middleware tests, construct `BearerAuthMiddleware` directly wrapping a simple stub ASGI app — don't boot the full FastMCP app. This isolates auth tests from FastMCP state entirely.
4. Never `importlib.reload` `mcp_searxng.server`. If a test needs different settings, construct a new app with those settings via a factory.

**Phase to address:** Testing phase (the conftest.py env-setting is a prerequisite for any test).

**Confidence:** HIGH — this is a very common fastMCP + pytest-asyncio pattern issue.

---

### Pitfall 20: GHCR-published packages default to "private" and inherit visibility from the repo — publish fails silently or package 404s

**What goes wrong:**
When you publish to `ghcr.io/magnus919/mcp-searxng` for the first time, the package is created as **private** by default, even if the source repo is public. Users running `docker pull ghcr.io/magnus919/mcp-searxng:latest` get "not found" (or "unauthorized" if they're authenticated to GHCR but not to your package). You don't know because your own pulls work (you're the owner).

Additionally: if your workflow's `GITHUB_TOKEN` lacks `packages: write` permission, the push fails with "denied: permission_denied" — but this error can be buried in buildx output and not surfaced clearly, especially if you're using the matrix strategy from Pitfall 9.

Multi-arch images use "attestations" (SBOM, provenance) that create *extra* untagged package versions, which make the GHCR UI confusing (one `latest` tag, but 5+ versions in the UI). Auto-cleanup tools can mistake these attestation images for orphans and delete them, breaking the manifest.

**Why it happens:**
GHCR's default-private posture is a sensible default for private packages but a gotcha for first-time publishers of public OSS. The attestation vs version confusion is a newer feature that not all cleanup tools handle correctly.

**Warning signs:**
- After first publish, `docker pull ghcr.io/magnus919/mcp-searxng:latest` as an anonymous user returns 404 or 401
- Your CI says "push succeeded" but the package page at `github.com/users/magnus919/packages/container/mcp-searxng` shows "Private"
- Running a cleanup action accidentally nukes the attestation images

**Prevention strategy:**
1. **After the first push, go to `github.com/users/magnus919/packages/container/mcp-searxng/settings` and change visibility to "Public".** This is a one-time manual step per package. Document it in a `PUBLISHING.md` or release checklist.
2. Set workflow permissions explicitly:
   ```yaml
   permissions:
     contents: read
     packages: write
     id-token: write  # for attestations
     attestations: write
   ```
3. After the first successful push, test from an anonymous shell: `docker logout ghcr.io; docker pull ghcr.io/magnus919/mcp-searxng:latest`. Automate this in CI as a post-publish smoke test.
4. If using GHCR cleanup actions (snok/container-retention-policy, etc.), configure them to **skip attestation/SBOM images** — most have a flag for this (e.g., `skip-shas` or "multi-arch aware" mode).
5. Add `package.yml` metadata to the repo that connects the package to the repo (so the package page shows the README).

**Phase to address:** Publishing / CI phase.

**Confidence:** HIGH — widely reported first-time publisher issue.

---

### Pitfall 21: `uv.lock` committed but not used by the Dockerfile — lockfile drift between dev and prod

**What goes wrong:**
You commit `uv.lock`. The Dockerfile runs `uv sync` without `--frozen` or `--locked`. `uv sync` in its default mode will update `uv.lock` if it disagrees with `pyproject.toml`, and in a Docker build the lockfile is read-only from the build context but `uv sync` may print warnings or implicitly resolve differently. The result: the image you ship has different resolved versions than the lockfile you committed. Your tests (running against the lockfile on the host) pass; the image fails because a transitive dep is a different version.

Related: if you later add pip-audit or pip-compile-style security scanning in CI that checks the lockfile, it scans a different dependency set than the one actually in the image.

**Why it happens:**
`uv`'s default is forgiving; `--frozen` and `--locked` flags are opt-in.

**Prevention strategy:**
1. In Dockerfile, use `uv sync --frozen --no-dev` (exact lockfile, production deps only). If any drift exists, the build fails loud.
2. In CI lint step, run `uv lock --check` (or `uv sync --frozen --dry-run`) to ensure `uv.lock` is in sync with `pyproject.toml`.
3. In GitHub Actions dependabot/renovate PRs, ensure the PR also updates `uv.lock`. Most bots don't know how to regenerate it — you'll need a `dependabot.yml` or renovate config that runs `uv lock` post-update.
4. Pin `uv` itself in the Dockerfile by digest (not just version) so a `uv` bugfix doesn't change your lockfile resolution between builds.

**Phase to address:** Reproducible-builds phase.

**Confidence:** MEDIUM — the `--frozen` flag is well documented but easy to miss.

---

### Pitfall 22: Test fixtures that don't drop env vars leak across tests

**What goes wrong:**
You'll have `conftest.py` that sets `MCP_API_KEY=test-key`. A test that monkey-patches `MCP_API_KEY=different-key` via `monkeypatch.setenv(...)` works for that test — pytest restores env vars after. But if a test mutates a global `Settings` object, or if `conftest.py` imports `server.py` (which reads env at import), the module-level `settings` is already bound to the conftest's value; the monkey-patch has no effect. Tests silently use the wrong key and either all pass (rendering the test meaningless) or fail mysteriously.

Related: `pydantic-settings` caches environment via the `BaseSettings` constructor — if you `Settings()` twice, you get two instances but they both read env at construction time. Monkey-patching mid-test and constructing a new `Settings()` works; monkey-patching after `server.py` has imported does not affect the already-constructed `settings`.

**Why it happens:**
Import-time side effects + pytest's environment handling are two models that don't compose cleanly.

**Prevention strategy:**
1. **Never** access `mcp_searxng.server.settings` or `.client` directly from tests. Construct fresh `Settings(...)` instances per test with explicit kwargs:
   ```python
   def test_foo(monkeypatch):
       s = Settings(searxng_base_url="http://test", mcp_api_key="test-key")
       middleware = BearerAuthMiddleware(dummy_app, api_key=s.mcp_api_key.get_secret_value())
       ...
   ```
2. Add a `Settings.create_for_test(**overrides)` classmethod that bypasses `.env` loading.
3. In the refactor suggested in Pitfall 19, make `build_app(settings: Settings)` accept an explicit settings object, so tests never depend on the module-level one.
4. Add a "test isolation" assertion in conftest: `autouse=True` fixture that asserts `MCP_API_KEY` in `os.environ` before and after each test to catch leaks.

**Phase to address:** Testing phase.

**Confidence:** MEDIUM — this is a subtle pitfall that only shows up in larger test suites.

---

### Pitfall 23: "Pre-1.0 breaking changes are fine" is a lie to users who pin `:latest`

**What goes wrong:**
Semver says "anything goes in 0.x.y". You release v0.1.0, then v0.2.0 with a breaking change to tool parameters. Users who pinned `ghcr.io/magnus919/mcp-searxng:latest` in their compose auto-upgrade and their AI agents start failing because the tool schema changed. You're technically within your rights — but the first-time publisher experience is "my project's reputation tanked because I broke people." Users in self-hosted space overwhelmingly pin `:latest` because managing versions by hand is tedious.

This is amplified for MCP servers specifically because the *LLM client* caches tool schemas and doesn't know they changed until it tries to call the tool and gets a schema error.

**Why it happens:**
Semver documents that pre-1.0 is unstable; users ignore this because the package-manager ecosystem conditioned them to treat `^0.x.y` as "safe minor upgrade".

**Prevention strategy:**
1. **Tag semantics you commit to**, in writing in README:
   > Until v1.0.0, we treat **minor** version bumps (0.x.0) as potentially breaking and **patch** (0.x.y) as always safe. If you pin `:latest` you get the newest version, period. If you want to be safe, pin `:0.2` (auto-updates within 0.2.*) or `:0.2.3` (exact).
2. Use `docker/metadata-action` with both `type=semver,pattern={{version}}` and `type=semver,pattern={{major}}.{{minor}}`. Publish both `0.2.3` and `0.2` tags. Users then pin `:0.2`.
3. **Deprecation cycle** for tool parameters: when a field is renamed, keep the old name working for one minor release with a logged deprecation warning at tool call time.
4. **CHANGELOG.md is non-optional.** Adopt Keep a Changelog format. Use `towncrier` or `git-cliff` to auto-generate from commits if you want automation, but plain manual editing is fine too — hand-written changelogs are more useful than machine ones at small scale.
5. Add a "Breaking Changes" header to release notes on GitHub when anything non-trivial changes.
6. Do not add `latest` to the tag list for pre-1.0 releases at all — force users to pick a version. Or alternatively, make `latest` = "most recent non-breaking" and have `edge` = "most recent". But that requires discipline.

**Phase to address:** Publishing / CI phase (tag strategy decision).

**Confidence:** HIGH — lived experience from other OSS projects; docker/metadata-action supports the tagging strategy.

---

### Pitfall 24: MCP Inspector sends a custom header that bypasses some ASGI middleware patterns, and only supports one header

**What goes wrong:**
MCP Inspector (the official testing tool for MCP servers) has known limitations documented in `modelcontextprotocol/inspector` issues (`#750`, `#879`, `#905`):
- The UI only allows **one custom header** for Streamable HTTP transport (typically `Authorization`).
- Issue `#905`: Inspector doesn't send `Mcp-Session-Id` on `notifications/initialized` requests, breaking some stateful flows.
- Issue `#879`: Inspector CLI sometimes doesn't forward custom auth headers at all.

For your project: if you add a second required header (e.g., `X-Project-ID` for multi-tenant use, or a CSRF token), Inspector can't test it. If you need session IDs (which you will if you don't use `stateless_http=True`), Inspector may skip them on certain requests, making your server return 400.

Also: when testing your MCP server with Inspector, **Inspector sets `Origin: http://localhost:<port>` or similar**. If your Origin allowlist (Pitfall 1) doesn't include Inspector's origin, Inspector connects but is rejected with 403 and the UI shows a misleading error.

**Why it happens:**
Inspector is still evolving; it's the official testing tool but its UX trails the spec.

**Prevention strategy:**
1. Use *only* the `Authorization` header for auth (what you're already doing). Don't add required secondary headers.
2. In your v1 docs, put the exact Inspector connection steps: URL, header name, header value, and the Origin allowlist env var setting.
3. Test your server with the latest MCP Inspector version as part of the release checklist. Version-pin it in a local `.github/ISSUE_TEMPLATE/` comment.
4. If you use `stateless_http=True` (Pitfall 12), you also sidestep the Inspector session bug.
5. Ship a `Makefile` target `make inspect` that spins up Inspector with the right env variables pre-set.

**Phase to address:** Client-compatibility / publishing phase.

**Confidence:** MEDIUM — Inspector is improving; specific bugs may be fixed by the time you ship.

---

### Pitfall 25: httpx `follow_redirects=True` leaks the `Authorization` header to the redirect target

**What goes wrong:**
The current `SearXNGClient` sets `follow_redirects=True` on the httpx.AsyncClient. If the upstream SearXNG instance uses HTTP basic auth (`SEARXNG_USERNAME` + `SEARXNG_PASSWORD`), httpx applies the auth to every request — including redirects. If your `SEARXNG_BASE_URL=https://searxng.example.com` redirects to `https://attacker-controlled.example.com/...` (because of a DNS takeover, a misconfigured upstream, or a malicious `Location` header), **httpx sends your basic-auth credentials to the attacker.**

This is a known class of bug; the safe behavior is "don't follow redirects across hosts with credentials attached". httpx does not have a cross-host auth strip on redirect by default — unlike `requests`, which does.

**Why it happens:**
`follow_redirects=True` seems innocuous for a read-only API wrapper; credentials leakage on redirect is a rare but real class of attack that most implementations miss.

**Warning signs:**
- You set `follow_redirects=True` and also configure basic auth
- You don't have a "strip auth on cross-host redirect" policy
- Your upstream is over plain HTTP (not HTTPS)

**Prevention strategy:**
1. **Don't follow redirects at all** unless you have a reason. SearXNG `/search` and `/config` shouldn't redirect — if they do, it's likely a misconfiguration or a hostile response. Change `follow_redirects=True` to `False`.
2. If you must follow redirects, strip `Authorization` on cross-host redirects manually. httpx exposes `response.next_request` so you can rewrite it before calling `client.send(next_request)`.
3. Document the choice: "We don't follow HTTP redirects. If your SearXNG instance is behind a load balancer that issues 301/302 to different hosts, set `SEARXNG_BASE_URL` to the final URL."
4. Add a test: respx mocks `/search` to return a 302 to a different host; assert that the tool fails fast instead of following the redirect.

**Phase to address:** Hardening phase.

**Confidence:** HIGH — this is a documented class of vulnerability.

---

### Pitfall 26: Dockerfile with `python:3.12-slim` base + non-root user + uv = `.venv` permission issues on multi-stage builds

**What goes wrong:**
Multi-stage Dockerfile pattern for uv-based projects:
```dockerfile
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.12-slim
RUN useradd -u 1001 -m mcp
COPY --from=builder /app/.venv /app/.venv
USER mcp
WORKDIR /app
```

Problems:
- The `COPY --from=builder /app/.venv` copies as root. The non-root `mcp` user can read but not *write* to the venv. If anything tries to byte-compile a `.pyc` at import time, it fails with a permission error, logged as a warning but sometimes fatal.
- `uv sync` writes absolute paths into `.venv/bin/python` shebangs; if the path doesn't match at runtime (it does here, but for cross-platform builds from different hosts, it can desync).
- Alpine-based slim images have `musl` libc; precompiled manylinux wheels from PyPI are glibc-targeted. Wheels that look installed may fail at import with `ImportError: cannot open shared object file`. Stick with `python:3.12-slim-bookworm` (glibc), not alpine.
- If you don't pass `--python-preference managed` to uv, uv may use the system python which may or may not be the same minor version as in the final stage.

**Why it happens:**
The "just copy the .venv" pattern in tutorials assumes same-user single-stage. Multi-stage + non-root + byte-compile on import trips up the permission model.

**Prevention strategy:**
1. In the final stage, `chown -R mcp:mcp /app/.venv` after the COPY.
2. Pre-compile bytecode in the builder stage: `uv sync --frozen --no-dev --compile-bytecode`. Eliminates runtime .pyc writes entirely.
3. Explicitly use `python:3.12-slim-bookworm@sha256:...` (digest-pinned as CONCERNS.md notes) and avoid alpine.
4. In the Dockerfile, set `ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy`. `UV_LINK_MODE=copy` avoids hardlinks across mount boundaries, which fail in docker builds.
5. Add a post-build smoke test: `docker run --rm $IMAGE python -c "import mcp_searxng.server; print('ok')"`.

**Phase to address:** Reproducible-builds phase.

**Confidence:** HIGH — these are well-known uv-in-docker gotchas.

---

### Pitfall 27: GitHub Actions `GITHUB_TOKEN` doesn't get `packages:write` by default for Dependabot PRs

**What goes wrong:**
Your publish workflow uses `GITHUB_TOKEN` with `packages: write`. Works on your PRs. Then Dependabot opens a PR to bump httpx. The workflow runs — and the build-smoke step works, but **Dependabot-triggered workflows run with reduced permissions by default**. The token is read-only even if the workflow declares `packages: write`. Your smoke test doesn't actually need to push (it's just a build), so this wouldn't break things — UNTIL you add a release step that *does* push, and suddenly Dependabot PRs fail in weird ways.

Related: if you later use renovate, it opens PRs from a fork by default, and forks can't push to the package registry at all under any circumstances.

**Why it happens:**
GitHub's default permission posture for bot-triggered workflows is strict to prevent supply-chain attacks via compromised dependencies. This is a good default but surprising.

**Prevention strategy:**
1. Structure the workflow so publish only runs on `workflow_dispatch` or `push: tags: v*` events — not on PRs. Dependabot and other bots don't trigger tag events, so publishing never runs from their PRs.
2. On PRs, run only: lint, tests, `docker build` (no push).
3. For releases: manually trigger or use a trusted "release" workflow guarded by `if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/')`.
4. Document this in `PUBLISHING.md`: releases happen via `git tag v0.X.Y && git push --tags`, nothing else.

**Phase to address:** Publishing / CI phase.

**Confidence:** HIGH — GitHub docs on workflow permissions are explicit.

---

## Minor Pitfalls

### Pitfall 28: README badge overload is the new tech-debt signal

**What goes wrong:**
First-time publishers add 10+ badges (build, coverage, license, version, downloads, PRs welcome, code style, Python versions, Docker pulls, contributions, stars, ...). Users skim badges. Finding the actual *what-does-this-do* paragraph takes two scrolls. Experienced OSS maintainers have documented this as a readability anti-pattern.

**Prevention:**
Max 4 badges: (1) CI status, (2) Version/Release, (3) License, (4) Container pulls or GHCR link. Put them in one line below the project title. Everything else goes in `CONTRIBUTING.md` or a metadata footer.

**Phase:** Publishing phase. **Confidence:** MEDIUM (stylistic, but consistent OSS guidance).

---

### Pitfall 29: Docker healthcheck's inline Python one-liner depends on `urllib.request` — which issues `User-Agent: Python-urllib/3.x` that SearXNG's limiter might classify as bot

**What goes wrong:**
The current `docker-compose.yml` healthcheck uses:
```yaml
python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"MCP_PORT\"]}/healthz').read()"
```

This only hits your own MCP server's `/healthz`, which is bypassed by auth — fine. But if you later add a `/readyz` that calls upstream SearXNG, and the ready check runs via the same pattern, the default `urllib` User-Agent is `Python-urllib/3.12`, which SearXNG's limiter flags as bot traffic. The readiness check then reports failures when SearXNG blocks it, and Docker healthchecks flap.

**Prevention:**
- Keep `/healthz` shallow. The deep check (`/readyz`) is hit by `curl` or a dedicated script, not from the Docker healthcheck.
- If you must check upstream reachability from the healthcheck, set a custom User-Agent: `urllib.request.Request(url, headers={"User-Agent": "mcp-searxng-healthcheck/1.0"})`.
- Better yet: install `curl` in the Dockerfile and use `curl -fsS http://127.0.0.1:$MCP_PORT/healthz || exit 1`. Slim image + curl adds ~1MB.

**Phase:** Bundled-compose / hardening phase. **Confidence:** MEDIUM.

---

### Pitfall 30: `pyproject.toml` `>=` version floors don't constrain upper bounds — one breaking release in `mcp` SDK ships a broken `docker compose up` to users

**What goes wrong:**
`mcp[cli]>=1.2.0` with no upper bound. A user doing a fresh build months later gets `mcp[cli]==2.0.0` which has breaking API changes. Their image is broken. You can't repro because your dev environment still has 1.x. The uv.lock (Pitfall 21) helps IF it's properly respected.

**Prevention:**
- Keep `uv.lock` committed and enforced (Pitfall 21).
- In `pyproject.toml`, add upper bounds for APIs you consume directly: `mcp[cli]>=1.2.0,<2.0.0`. Update the ceiling when you test against a new major.
- Use Dependabot/Renovate to PR these updates so you see the upgrade deliberately.
- Document the versioning policy: "We pin major versions of direct deps. Tracking new majors is done via explicit PRs, not automated."

**Phase:** Reproducible-builds / dependency-pinning phase. **Confidence:** HIGH.

---

### Pitfall 31: `public_instance: false` in SearXNG settings is required but not default in some images

**What goes wrong:**
Bundled compose gotcha variant: some SearXNG docker images default `server.public_instance: true`, which (when combined with `limiter: true`) forces the limiter to operate in the strictest mode designed for public scraper-facing instances. For your internal-only use, this is wrong. If you set `limiter: false` (Pitfall 7) but forget `public_instance: false`, some SearXNG versions warn and you get unexpected behavior.

**Prevention:** Explicitly set both in your bundled `settings.yml`:
```yaml
server:
  public_instance: false
  limiter: false
```

**Phase:** Bundled-compose phase. **Confidence:** MEDIUM.

---

### Pitfall 32: The `SECURITY.md` file format matters — GitHub Security Advisory integration requires specific structure

**What goes wrong:**
First-time publisher writes a free-form `SECURITY.md` with "email me at X". GitHub's security advisory workflow (private disclosure, coordinated CVE assignment) needs specific keys to auto-detect. Without them, GitHub doesn't surface your project in its vulnerability database when users search.

**Prevention:**
Use GitHub's recommended `SECURITY.md` template via `gh repo view --web` → Security tab → "Set up a security policy". This creates a file with the expected format. Include:
- Private vulnerability reporting enabled in repo settings
- `SECURITY.md` with "Reporting a Vulnerability" heading and specific text GitHub's advisory matcher recognizes
- Explicit list of supported versions (which is trivial for v0.x: "only the latest release")
- Out-of-band contact: a public key or GitHub private advisory link, not a plain email (avoids address harvesting).

**Phase:** Publishing / OSS-hygiene phase. **Confidence:** MEDIUM.

---

### Pitfall 33: Apache 2.0 source file header omission breaks the "complete license" claim

**What goes wrong:**
Apache 2.0 license text (in `LICENSE.md`) has an explicit appendix: "How to apply the Apache License to your work" that says each source file SHOULD have a header comment:
```
# Copyright 2026 Magnus Hedemark
#
# Licensed under the Apache License, Version 2.0 (the "License");
# ...
```
None of the current `.py` files have this header. For most legal purposes, `LICENSE.md` at the repo root is sufficient — courts have ruled this way. But corporate legal teams sometimes have automated tooling (OSS Review Toolkit, ScanCode, FOSSA, Black Duck) that scans for per-file headers and flags files without them as "unknown license". This blocks adoption at bigger orgs.

**Prevention:**
- Add Apache 2.0 short-header to each `.py` file: `# SPDX-License-Identifier: Apache-2.0\n# Copyright 2026 Magnus Hedemark`. The SPDX identifier line is enough for all modern scanners.
- Automate with a pre-commit hook (`addlicense`, `licenseheaders`, or manual check).
- Add a CI check: `grep -L "SPDX-License-Identifier" src/**/*.py && exit 1`.

**Phase:** OSS-hygiene phase. **Confidence:** MEDIUM.

---

## Technical Debt Patterns

Shortcuts that seem reasonable but create long-term problems. Everything in `CONCERNS.md` is already tagged as tech debt; below are traps specific to the production-hardening effort that aren't in that list.

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|---|---|---|---|
| Keep `BaseHTTPMiddleware` because "it works" (Pitfall 2) | Skip 1-2 hours of rewrite | Silent streaming OOMs, lost audit logs, hidden exceptions | Never — refactor to pure ASGI |
| Use Context7 training-data-era examples of FastMCP middleware without re-verifying | Ship faster | Copy-pasted bugs (issues #713, #1300, #1304) end up in prod | Never — always verify against current SDK issues |
| `stateless_http=False` with session management | Matches what clients "expect" | You now own session bug surface + lifespan bug (#1300) + BaseHTTPMiddleware streaming bug | Only if a specific client requires SSE (document which) |
| QEMU multi-arch build "because native arm64 is complicated" | 10 lines of workflow YAML | 30+ minute builds, free-tier minute burn, wheel cross-compile failures | Only if you don't care about build time |
| `COPY . .` in Dockerfile to "grab everything" | Don't miss files | `.env`, `.claude/`, `.planning/` leak into image | Never — `.dockerignore` + specific COPYs (already partially in place) |
| Ship `docker-compose.yml` as-is, tell users "edit it" | No need to template | Users' first experience is hand-editing YAML | Only if the README is explicit about what to edit and why |
| Skip CHANGELOG.md "because we're pre-1.0" | One less file to maintain | Users pinning `:latest` get surprised; you can't communicate changes | Never |
| Rely on `readme.md` for security disclosure contact | Low effort | Researchers email publicly, CVEs get ambiguous disclosure history | Only as a temporary measure before `SECURITY.md` lands |

---

## Integration Gotchas

Common mistakes specific to connecting this stack's external services. `INTEGRATIONS.md` already documents the *happy path*; this is where things fall off.

| Integration | Common Mistake | Correct Approach |
|---|---|---|
| **SearXNG `/search?format=json`** | Assume JSON is enabled upstream (Pitfall 5) | Ship `settings.yml` with `search.formats: [html, json]`; verify with smoke test |
| **SearXNG `/search?format=json`** | Pass `User-Agent: python-httpx/0.27` (httpx default) | Set a recognizable UA: `mcp-searxng/0.X.Y (+https://github.com/magnus919/mcp-searxng)` — both for ops visibility and to avoid SearXNG's bot heuristics |
| **SearXNG limiter** | Leave it on for an internal MCP client (Pitfall 7) | `limiter: false` in bundled compose; rate-limit at MCP layer |
| **SearXNG `/search` with `engines`** | Pass a user-supplied engine name (Pitfall: upstream 500 or silent fallback) | Validate `engines` items against cached `list_engines` result; reject unknown names before dispatching |
| **SearXNG `/config`** | Call on every `list_engines` invocation (performance, not correctness) | TTL cache in memory (CONCERNS.md medium); wire invalidation on upstream error |
| **SearXNG trailing slash** | `SEARXNG_BASE_URL=https://searxng.example.com/` with trailing slash interacts weirdly with `httpx.base_url` + path `/search` under different httpx versions | Your code already does `.rstrip("/")` in `config.py` — good. Add a test for both trailing-slash and no-trailing-slash URLs |
| **Upstream HTTP basic auth + follow_redirects** | Credentials leak on cross-host redirect (Pitfall 25) | `follow_redirects=False` or manual strip |
| **MCP client headers** | Assume they send `Mcp-Session-Id` on every request after init | They don't always; use `stateless_http=True` (Pitfall 12) to avoid the whole issue |
| **Docker Compose + SearXNG + Valkey** | Ship Valkey "just in case" | Don't — you disabled the limiter (Pitfall 7); Valkey is dead weight and another dep to patch |
| **GHCR + attestations** | Let cleanup actions prune "untagged" images (Pitfall 20) | Use multi-arch-aware cleanup action; preserve attestation/SBOM versions |

---

## Performance Traps

`CONCERNS.md` notes this project is a thin proxy bounded by upstream; real performance concerns are small. These are the specific scale cliffs that apply anyway.

| Trap | Symptoms | Prevention | When It Breaks |
|---|---|---|---|
| Single `httpx.AsyncClient` connection pool sized for one worker, but someone deploys 4+ uvicorn workers | Pool exhaustion under load; `httpx.PoolTimeout` | Document that this project uses 1 uvicorn worker; if you add worker support, size pool per worker | >1 uvicorn worker (default is 1; your compose doesn't set it) |
| `BaseHTTPMiddleware` unbounded queue (Pitfall 2) | OOM on slow-client streaming | Pure ASGI middleware | Any slow client + long-running tool call |
| `/healthz` response is static, probed every 30s from Docker but also from any network scanner (CONCERNS.md notes) | Log spam, minor CPU | Don't log `/healthz` requests; filter in access log | Always under probing; no real performance impact |
| `list_engines` hitting upstream on every call (CONCERNS.md medium) | Latency on repeat calls, upstream load | TTL cache (5 min default) | Any client that calls `list_engines` before every `search` (common LLM pattern) |
| Retries with no jitter piling up on upstream during a brief outage | Thundering herd when upstream recovers | `wait_random_exponential` (Pitfall 14) | Multiple concurrent MCP clients + brief upstream 5xx |
| Structured logging with `json.dumps` on every log line | CPU overhead dwarfs the rest of the app | Use `structlog` with pre-compiled processors or orjson for dumps | Request rate > 100/s (you won't hit this) |

---

## Security Mistakes

Beyond the OWASP basics. Domain-specific issues for an auth-gated search proxy.

| Mistake | Risk | Prevention |
|---|---|---|
| No Origin header validation (Pitfall 1) | DNS rebinding attack from a public website against LAN-hosted server | MCP_ALLOWED_ORIGINS env var + middleware check |
| Case-sensitive bearer scheme comparison (Pitfall 4) | Interop rejection of valid clients, or a subtle bypass if someone uses `==` | Split scheme from token, compare scheme case-insensitive, `compare_digest` the token |
| `Authorization` header logged in debug mode | Credential leakage to logs (and log aggregators) | Never log headers; add an explicit denylist in the log formatter if using structlog |
| `SEARXNG_PASSWORD` readable via `/proc/<pid>/environ` | Container sidecars or privileged processes can steal it | Use Docker secrets or read from a file, not env — optional for v1, document as a future improvement |
| Query logged at INFO (CONCERNS.md 🟢) | PII leakage via logs | Move to DEBUG, or hash + length-only at INFO |
| `follow_redirects=True` + basic auth (Pitfall 25) | Credential theft via hostile upstream redirect | `follow_redirects=False` |
| Bearer token shown in `.env.example` | Users copy the example literally and never change it | Put `MCP_API_KEY=REPLACE_ME_RUN_openssl_rand_hex_32` and fail startup if the value equals this literal |
| No minimum-entropy check on `MCP_API_KEY` | Operators set `MCP_API_KEY=hunter2` | Add a `len >= 32` and `entropy check` at Settings validation; refuse to start with weak key |
| Upstream SearXNG behind HTTP (not HTTPS) | Plaintext query traffic on the wire | Don't validate this in code (legitimate internal use case), but document prominently |
| Responding to `OPTIONS /mcp` without auth gate | CORS preflight reflecting headers leaks Origin info to unauthenticated parties | Short-circuit OPTIONS with a strict allowlist — or return 405 |
| `WWW-Authenticate: Bearer` header leaks "this is a bearer-auth server" to unauthenticated probes | Minor fingerprinting risk | Accept this as the RFC 7235 compliant behavior; noting only for completeness |

---

## Client Compatibility Matrix

Based on the research, here's a minimum viable compatibility matrix to test against before v1 publishes:

| Client | Transport | Default Status | Notes |
|---|---|---|---|
| **Claude Desktop** | stdio only | Requires stdio entry point | Use the `--stdio` flag via `uvx` or a node stdio-to-http proxy |
| **Claude Code CLI** | stdio, SSE, Streamable HTTP | Supports all three | Primary target for the owner's use case |
| **Cline** (VS Code) | Streamable HTTP ("streamableHttp") | Works | Config uses camelCase `streamableHttp` not `streamable-http` |
| **Continue** (VS Code / JetBrains) | SSE, Streamable HTTP (`type: streamable-http`) | Works | Reads `~/.continue/config.json` |
| **MCP Inspector** | Streamable HTTP, stdio | Works with caveats | Only supports ONE custom header (Pitfall 24); Inspector sets its own Origin |
| **Cursor** | Streamable HTTP, stdio | Works | Similar config to Claude Desktop |
| **Custom Python client via `mcp` SDK** | All | Works | Development/smoke-test client |

**Recommended minimum test set for v1:**
1. **MCP Inspector** — this is the canonical debug harness; if Inspector can't connect, something is wrong
2. **Claude Code CLI via Streamable HTTP** — owner's primary use case
3. **Claude Desktop via stdio entry point** — broadest public-facing client
4. **One SSE-requiring client** (Continue) to verify `stateless_http=True, json_response=True` doesn't break it (or document that it does and provide a workaround env var)

---

## "Looks Done But Isn't" Checklist

Things that appear complete but have non-obvious gaps.

- [ ] **Bearer auth**: Works for `Bearer <key>` — verify it also works for `bearer <key>` (Pitfall 4).
- [ ] **Bearer auth**: 401 on wrong token — verify no timing difference (`secrets.compare_digest` — already correct).
- [ ] **Bearer auth**: Rejects missing header — verify it *also* rejects `Authorization: ` (empty value) and `Authorization: Basic xxx` (wrong scheme).
- [ ] **`/healthz` bypass**: Works with GET — verify POST to `/healthz` also returns 200 (or 405). Don't leak auth behavior based on method.
- [ ] **Origin validation** (new): Verify with a cross-origin `Origin` header → 403; same-origin → allow (Pitfall 1).
- [ ] **Middleware**: Rewritten as pure ASGI (Pitfall 2) — verify `lifespan` scope passes through correctly.
- [ ] **Graceful shutdown**: Lifespan hook actually fires (Pitfall 3) — verify via integration test that observes startup + shutdown logs.
- [ ] **Retries**: Retry only on connection errors and specific 5xx (Pitfall 14) — verify 4xx is NOT retried.
- [ ] **Retries**: Cumulative time budget bounded (Pitfall 15) — verify total time < client timeout even in worst case.
- [ ] **Bundled compose**: SearXNG JSON format enabled (Pitfall 5) — verify with `curl ... /search?format=json` returns JSON not HTML.
- [ ] **Bundled compose**: SearXNG secret_key changed from default (Pitfall 6) — verify SearXNG container is not in restart loop on first run.
- [ ] **Bundled compose**: SearXNG limiter disabled (Pitfall 7) — verify 20 rapid consecutive searches all succeed.
- [ ] **Bundled compose**: Service ordering works on slow hosts (Pitfall 16) — test on a rate-limited VM or Raspberry Pi, not just your laptop.
- [ ] **GHCR image**: Publicly pullable anonymously (Pitfall 20) — verify `docker logout ghcr.io && docker pull ghcr.io/magnus919/mcp-searxng:latest` works.
- [ ] **GHCR image**: Multi-arch manifest works on arm64 (`docker pull --platform linux/arm64 ...`).
- [ ] **GHCR image**: SBOM / provenance attestations attached (verifiable with `docker buildx imagetools inspect`).
- [ ] **stdio transport**: Nothing leaks to stdout except JSON-RPC frames (Pitfall 13) — verify with `python -m mcp_searxng --stdio 2>/dev/null` shows pure JSON.
- [ ] **stdio transport**: All logging (including httpx, asyncio warnings) goes to stderr.
- [ ] **Tests**: Pass in full suite AND in isolation (Pitfall 8) — `pytest tests/` and `pytest tests/test_one.py` both pass.
- [ ] **Tests**: Test collection works without env vars set AT ALL (Pitfall 19) — either conftest.py sets them, or test fixtures construct `Settings()` directly.
- [ ] **README**: Threat model documented — mentions DNS rebinding, bearer token entropy, host binding.
- [ ] **README**: Quick start works — fresh clone + `.env` from example + `docker compose up` + a single `curl` returns a search result, all in under 5 minutes on a new machine.
- [ ] **CHANGELOG**: Present, Keep-a-Changelog format, filled in for v0.1.0.
- [ ] **SECURITY.md**: Present, uses GitHub's template, private reporting enabled.
- [ ] **LICENSE headers**: SPDX-License-Identifier in every source file (Pitfall 33) — optional but recommended for adoption.
- [ ] **Name**: Verified no conflict or conflict explicitly acknowledged in README (Pitfall 10).

---

## Recovery Strategies

When pitfalls occur despite prevention, how to recover quickly.

| Pitfall | Recovery Cost | Recovery Steps |
|---|---|---|
| Shipped with default `ultrasecretkey` (Pitfall 6) | LOW | Patch release that generates a key at first run; document in release notes |
| Shipped without Origin validation (Pitfall 1) | MEDIUM | Emergency patch release, CVE advisory via GitHub Security, notify known users via release notes |
| Shipped broken `BaseHTTPMiddleware` (Pitfall 2) causing intermittent OOM | MEDIUM | Rewrite middleware, patch release, document the fix in the advisory |
| Name collision discovered post-publish (Pitfall 10) | HIGH | Rename package, publish new package, deprecate old, redirect users — painful |
| GHCR published as private (Pitfall 20) | LOW | Flip visibility in GitHub UI; retroactively fix; users will see "package pulled from private" until they re-pull |
| Lifespan not running on startup (Pitfall 3) | LOW | Document as known issue; move cleanup out of lifespan to uvicorn server hook |
| QEMU builds timeout (Pitfall 9) | LOW | Switch to matrix strategy with free arm64 runners; re-run workflow |
| Bearer case sensitivity bug (Pitfall 4) | LOW | Patch release; most clients send `Bearer` (capitalized) so blast radius is small |
| Rate-limit IP confusion behind proxy (Pitfall 17) | LOW | Add `MCP_PROXY_HEADERS` env var, document, patch release |
| stdio transport corruption (Pitfall 13) | MEDIUM | Audit every module import for stdout writes; patch; users need to update |
| Users pinning `:latest` broke by v0.2.0 (Pitfall 23) | HIGH | Publish a `:0.1-compat` tag pointing to last 0.1.x; communicate in release notes and via GitHub Discussions |

---

## Pitfall-to-Phase Mapping

How v1 roadmap phases should address these pitfalls. Phase names are suggestive; adapt to the roadmap.

| Pitfall | Primary Phase | Verification |
|---|---|---|
| 1. Origin validation | Hardening | Test asserts 403 for unlisted Origin |
| 2. BaseHTTPMiddleware rewrite | Hardening | Pure ASGI middleware; no BaseHTTPMiddleware subclass |
| 3. Lifespan bug | Hardening (graceful shutdown) | Integration test observes startup/shutdown; or uvicorn hook bypass |
| 4. Bearer case sensitivity | Hardening (middleware rewrite) | Test for `bearer` (lowercase) returns 200 |
| 5. SearXNG JSON format | Bundled compose | Smoke test: `curl ... ?format=json` returns JSON |
| 6. SearXNG secret_key | Bundled compose | Smoke test: fresh clone + compose up + SearXNG healthy within 60s |
| 7. SearXNG limiter | Bundled compose | Test: 20 consecutive searches succeed |
| 8. httpx event loop | Testing | Test suite runs in full without event-loop errors |
| 9. QEMU multi-arch | CI / Publishing | Build workflow uses native arm64 runners, not QEMU |
| 10. Name collision | Publishing (pre-tag) | README acknowledges other mcp-searxng projects; decision logged |
| 11. host=0.0.0.0 + Origin | Hardening | Default changed to 127.0.0.1; README documents |
| 12. stateless_http architecture | Hardening (architecture) | Decision logged in PROJECT.md Key Decisions |
| 13. stdio stdout pollution | stdio transport | Test: subprocess stdio mode, assert stdout is pure JSON |
| 14. Retry scope + idempotency | Hardening (retries) | Tests for 4xx-no-retry, 5xx-retry, POST-warning |
| 15. Retry + timeout budget | Hardening (timeouts) | Test: worst case total time < SEARXNG_TOTAL_BUDGET |
| 16. Compose healthcheck ordering | Bundled compose | Smoke test on slow host (CI with throttled runner) |
| 17. Reverse proxy IP resolution | Hardening (rate limit) | Test with mocked X-Forwarded-For |
| 18. respx matcher semantics | Testing | Test helpers use route + post-hoc assertions |
| 19. Module-scoped FastMCP leakage | Testing (first task) | Tests don't import server.py's module-level state |
| 20. GHCR visibility | Publishing | Post-publish smoke test: anonymous pull works |
| 21. uv.lock frozen | Reproducible builds | Dockerfile uses `--frozen`; CI checks lockfile sync |
| 22. Env var test leakage | Testing | autouse fixture asserts env clean between tests |
| 23. Semver pre-1.0 breaking | Publishing / docs | CHANGELOG + `:0.1` style tags; policy in README |
| 24. Inspector limitations | Client compat | Release checklist includes Inspector test |
| 25. Redirect credential leakage | Hardening | `follow_redirects=False`; test for 302 → failure |
| 26. Dockerfile multi-stage | Reproducible builds | Post-build smoke test: `docker run $IMAGE python -c "..."` |
| 27. Dependabot permission model | CI / Publishing | Release workflow gated on tag events only |
| 28. Badge overload | OSS hygiene | Max 4 badges enforced in README review |
| 29. Healthcheck UA bot | Bundled compose | `curl`-based healthcheck, or custom UA |
| 30. No upper version bounds | Reproducible builds | `mcp[cli]>=1.2.0,<2.0.0` style in pyproject.toml |
| 31. public_instance setting | Bundled compose | Explicit in shipped settings.yml |
| 32. SECURITY.md format | OSS hygiene | GitHub-generated template used |
| 33. License headers | OSS hygiene | SPDX identifier in each .py file |

---

## Cross-Cutting Themes

A few patterns emerge from the pitfalls above that the roadmap should internalize:

1. **The MCP spec has MUST requirements the SDK doesn't enforce.** Origin validation (Pitfall 1), 127.0.0.1 bind (Pitfall 11), auth (already done). Read the spec yourself before v1. Don't trust the SDK to save you.

2. **The `BaseHTTPMiddleware` foundation has known issues that compound with Streamable HTTP.** Rewriting as pure ASGI middleware is cheap insurance that also fixes multiple problems at once (Pitfalls 2, 3, 8, 19 all get easier).

3. **`stateless_http=True, json_response=True` is architecturally simpler and sidesteps multiple SDK bugs.** The tradeoff is client compatibility risk. Default to it; document the override.

4. **The bundled compose is more dangerous than the single container.** Every pitfall 5-7 and 16 comes from owning someone else's container (SearXNG) in your deliverable. The choice to bundle commits you to maintaining a parallel config file and testing SearXNG upgrades alongside yours. Ensure the roadmap allocates time for this.

5. **Free-tier GitHub Actions is capable but requires specific incantations.** Use native arm64 runners (Pitfall 9), scope workflow triggers carefully (Pitfall 27), and don't waste minutes on QEMU.

6. **Tests must drive the refactor, not follow it.** Pitfalls 8, 19, 22 all stem from the current module-level side-effect pattern. Starting tests requires first changing the code to be testable. Flag this in the testing phase as "phase 1 = refactor for testability, phase 2 = add tests".

7. **Every "just ship it" shortcut you consider has a well-known failure mode**, and most of them are documented in the tool's own issue tracker. Before reaching for a "quick fix", grep the relevant project's GitHub issues for the specific pattern you're using.

---

## Sources

### MCP Specification and SDK

- [MCP Specification: Transports (2025-03-26)](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports) — Origin validation MUST requirement
- [modelcontextprotocol/python-sdk Issue #1300 — Lifespan does not execute on startup streamable-http](https://github.com/modelcontextprotocol/python-sdk/issues/1300) — Pitfall 3 (P0, confirmed in v1.13.1-1.18.0)
- [modelcontextprotocol/python-sdk Issue #1304 — Lifespan enters and exits for each request when stateless_http=True](https://github.com/modelcontextprotocol/python-sdk/issues/1304) — Pitfall 3
- [modelcontextprotocol/python-sdk Issue #713 — how to manage multi streamable http server lifespan](https://github.com/modelcontextprotocol/python-sdk/issues/713)
- [modelcontextprotocol/python-sdk Issue #1269 — FastMCP server death on client HEAD calls](https://github.com/modelcontextprotocol/python-sdk/issues/1269) — server crash on HEAD requests
- [modelcontextprotocol/python-sdk Issue #1367 — Mounting Streamable HTTP MCP on FastAPI doesn't work](https://github.com/modelcontextprotocol/python-sdk/issues/1367)
- [modelcontextprotocol/python-sdk Issue #702 — Auth for MCP - Starlette middleware vs OAuthProvider](https://github.com/modelcontextprotocol/python-sdk/issues/702)
- [MCP Python SDK on PyPI (1.9.1)](https://pypi.org/project/mcp/1.9.1/)
- [modelcontextprotocol/inspector Issue #750 — Support for Multiple Custom Headers](https://github.com/modelcontextprotocol/inspector/issues/750) — Pitfall 24
- [modelcontextprotocol/inspector Issue #879 — Cannot Pass Custom Authentication Headers](https://github.com/modelcontextprotocol/inspector/issues/879)
- [modelcontextprotocol/inspector Issue #905 — Mcp-Session-Id not set for notifications/initialized](https://github.com/modelcontextprotocol/inspector/issues/905)

### Starlette BaseHTTPMiddleware issues

- [Kludex/starlette Issue #1678 — Deprecating BaseHTTPMiddleware](https://github.com/Kludex/starlette/issues/1678) — Pitfall 2
- [Kludex/starlette Issue #1012 — Memory usage streaming large responses](https://github.com/Kludex/starlette/issues/1012)
- [Kludex/starlette Issue #919 — Background tasks don't work with BaseHTTPMiddleware](https://github.com/Kludex/starlette/issues/919)
- [Kludex/starlette Issue #2093 — HTTPMiddleware breaks BackgroundTasks](https://github.com/Kludex/starlette/issues/2093)
- [Kludex/starlette Issue #2893 — Exception raised from BaseHTTPMiddleware bug](https://github.com/Kludex/starlette/issues/2893)

### httpx event loop / AsyncClient

- [encode/httpx Issue #2058 — AsyncClient does not support multiple event loops](https://github.com/encode/httpx/issues/2058) — Pitfall 8
- [encode/httpx Discussion #2959 — RuntimeError: Event loop is closed with shared AsyncClient](https://github.com/encode/httpx/discussions/2959)
- [encode/httpx Discussion #2489 — AsyncClient across asyncio.run() calls](https://github.com/encode/httpx/discussions/2489)
- [encode/httpx Discussion #3163 — Event loop is closed with global client](https://github.com/encode/httpx/discussions/3163)
- [encode/httpx Issue #1141 — Retries](https://github.com/encode/httpx/issues/1141) — Pitfall 14
- [HTTPX Transports documentation](https://www.python-httpx.org/advanced/transports/) — retries parameter scope

### SearXNG

- [SearXNG Limiter Documentation](https://docs.searxng.org/admin/searx.limiter.html) — Pitfall 7
- [SearXNG Bot Detection](https://docs.searxng.org/src/searx.botdetection.html)
- [SearXNG Search API: JSON format disabled by default](https://docs.searxng.org/dev/search_api.html) — Pitfall 5
- [searxng/searxng Issue #2515 — Google actively blocking SearXNG instances](https://github.com/searxng/searxng/issues/2515)
- [searxng/searxng Issue #4505 — Bot Detection fails to receive x-forwarded-for](https://github.com/searxng/searxng/issues/4505)
- [searxng/searxng Discussion #3542 — not returning json results, only html](https://github.com/searxng/searxng/discussions/3542)
- [searxng/searxng-docker repository](https://github.com/searxng/searxng/blob/master/searx/settings.yml)
- [Mandatory change for SearXNG public instances (gist)](https://gist.github.com/unixfox/4e22730769540fe5b9f1943a86439761) — Pitfall 6

### GitHub Actions / GHCR

- [GitHub Changelog: Linux arm64 hosted runners free for public repos (2025-01-16)](https://github.blog/changelog/2025-01-16-linux-arm64-hosted-runners-now-available-for-free-in-public-repositories-public-preview/) — Pitfall 9
- [GitHub Changelog: arm64 hosted runners GA for public repos (2025-08-07)](https://github.blog/changelog/2025-08-07-arm64-hosted-runners-for-public-repositories-are-now-generally-available/)
- [Building Multi-Platform Docker Images for ARM64 on GitHub Actions](https://www.blacksmith.sh/blog/building-multi-platform-docker-images-for-arm64-in-github-actions) — matrix strategy
- [docker/build-push-action Issue #982 — Multiplatform build slows after first platform](https://github.com/docker/build-push-action/issues/982)
- [docker/setup-qemu-action Issue #22 — Performance: builds very slow with QEMU](https://github.com/docker/setup-qemu-action/issues/22)
- [GHCR Working with the Container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) — Pitfall 20
- [snok/container-retention-policy (multi-arch aware cleanup)](https://github.com/snok/container-retention-policy)
- [docker/metadata-action semver tag examples](https://github.com/docker/metadata-action) — Pitfall 23

### Streamable HTTP + Security

- [MCP Streamable HTTP Security Considerations (Medium, Yani)](https://medium.com/@yany.dong/mcp-streamable-http-transport-security-considerations-and-guidance-2797cfbc9b19)
- [Agentic Danger: DNS Rebinding Exposes Internal MCP Servers (Straiker)](https://www.straiker.ai/blog/agentic-danger-dns-rebinding-exposing-your-internal-mcp-servers) — Pitfalls 1, 11
- [Why MCP's Move Away from Server Sent Events Simplifies Security (Auth0)](https://auth0.com/blog/mcp-streamable-http/)

### RFC and Bearer Token Case Sensitivity

- [RFC 7235 §2.1 — Authentication scheme case insensitivity](https://www.rfc-editor.org/rfc/rfc7235#section-2.1) — Pitfall 4
- [The Curious "Case" of the Bearer Scheme (Auth0 blog)](https://auth0.com/blog/the-bearer-token-case/)

### pytest-asyncio + respx

- [pytest-dev/pytest-asyncio Issue #944 — Session scoped event loop not actually session scope](https://github.com/pytest-dev/pytest-asyncio/issues/944) — Pitfall 8
- [pytest-dev/pytest-asyncio Issue #950 — loop_scope returns incorrect event_loop](https://github.com/pytest-dev/pytest-asyncio/issues/950)
- [respx test case examples](https://lundberg.github.io/respx/examples/) — Pitfall 18

### MCP stdio transport

- [Debugging MCP Servers: Practical Troubleshooting Guide](https://chatforest.com/guides/debugging-mcp-servers/) — stdout pollution
- [MCP Server stdout pollution (Postman community)](https://community.postman.com/t/mcp-server-stdout-pollution-causing-invalid-json-rpc-messages-in-claude-desktop/89753) — Pitfall 13
- [jlowin/fastmcp Issue #399 — FastMCP STDIO TaskGroup crash](https://github.com/jlowin/fastmcp/issues/399)

### MCP Client Compatibility

- [Claude Desktop stdio-only limitation (modelcontextprotocol discussion)](https://github.com/orgs/modelcontextprotocol/discussions/16)
- [Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp)
- [Complete Guide to MCP Config Files (Claude Desktop, Cursor, Cline, Continue)](https://mcpplaygroundonline.com/blog/complete-guide-mcp-config-files-claude-desktop-cursor-lovable)
- [streamable http not working with claude desktop (GH discussion)](https://github.com/modelcontextprotocol/modelcontextprotocol/discussions/1940)

### Docker + uv + Reproducibility

- [Using uv in Docker (official guide)](https://docs.astral.sh/uv/guides/integration/docker/) — Pitfall 26
- [Production-ready Python Docker Containers with uv (Hynek)](https://hynek.me/articles/docker-uv/)
- [Optimal Dockerfile for Python with uv (Depot)](https://depot.dev/docs/container-builds/optimal-dockerfiles/python-uv-dockerfile)

### Naming Collision

- [ihor-sokoliuk/mcp-searxng (TypeScript, Docker Hub)](https://github.com/ihor-sokoliuk/mcp-searxng) — Pitfall 10
- [mcp-searxng on PyPI](https://pypi.org/project/mcp-searxng/)
- [searxng-mcp on PyPI](https://pypi.org/project/searxng-mcp/)
- [searxng-simple-mcp on PyPI](https://pypi.org/project/searxng-simple-mcp/)
- [mcp-server-searxng on PyPI](https://pypi.org/project/mcp-server-searxng/)

### FastMCP Deployment

- [FastMCP HTTP Deployment (gofastmcp.com — jlowin fork docs)](https://gofastmcp.com/deployment/http)
- [FastMCP HTTP Server and Deployment (deepwiki)](https://deepwiki.com/jlowin/fastmcp/4-http-server-and-deployment)

### Rate Limiting / Reverse Proxies

- [SlowApi documentation](https://slowapi.readthedocs.io/) — Pitfall 17
- [laurentS/slowapi (GitHub)](https://github.com/laurentS/slowapi)
- [uvicorn ProxyHeadersMiddleware](https://www.uvicorn.org/settings/#http)

### Confidence Summary

| Area | Confidence | Basis |
|---|---|---|
| MCP spec MUST requirements (Origin, 127.0.0.1) | HIGH | Direct spec text |
| Python SDK lifespan bugs | HIGH | Multiple open GitHub issues on official repo, confirmed in current versions |
| BaseHTTPMiddleware deprecation | HIGH | Starlette maintainer confirmation |
| SearXNG JSON disabled by default | HIGH | Official SearXNG docs + community issue threads |
| SearXNG secret_key refusal | HIGH | SearXNG source code + error message verbatim |
| SearXNG limiter blocks non-browser clients | HIGH | Limiter design documentation + multiple community issues |
| httpx event loop binding | HIGH | httpx issue tracker has explicit discussions |
| QEMU arm64 slowness on free runners | HIGH | Docker buildx issues + GitHub's own changelog on arm64 availability |
| Name collision on `mcp-searxng` | HIGH | Multiple existing packages verified |
| stateless_http=True architectural win | MEDIUM | Works in theory, empirical client compat is the unknown |
| MCP Inspector limitations | MEDIUM | Issues exist but may be fixed by release time |
| respx matcher quirks | MEDIUM | Documented but moving target |
| Docker compose healthcheck race | MEDIUM | Depends on host speed and SearXNG version |
| SECURITY.md format expectations | MEDIUM | GitHub tooling but no hard requirement |
| Bearer case sensitivity rejection | HIGH | RFC 7235 explicit |
| Redirect credential leakage | HIGH | httpx doesn't strip auth on redirects, confirmed in docs |

---

*Pitfalls research for: mcp-searxng v1 production-hardening, GHCR publish, bundled SearXNG compose*
*Researched: 2026-04-09*
