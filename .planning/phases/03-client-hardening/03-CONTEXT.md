# Phase 3: Client Hardening - Context

**Gathered:** 2026-04-10
**Status:** Ready for planning
**Mode:** auto

<domain>
## Phase Boundary

Add granular httpx timeouts, retry with bounded backoff (stamina), total-time budget, and disable follow_redirects so upstream failures are handled reliably.

**Requirements:** REL-01, REL-02, REL-03, SEC-08

**Success Criteria (from ROADMAP.md):**
1. `SearXNGClient` uses `httpx.Timeout(connect=5, read=15, write=5, pool=5)` with each dimension configurable via env vars
2. A respx test injects 2x503 then 200 and observes retry success; 3x503 raises; 4xx never retried
3. `SEARXNG_TOTAL_BUDGET` short value + slow upstream → `TimeoutError` within ~budget duration
4. `httpx.AsyncClient` configured with `follow_redirects=False`

</domain>

<decisions>
## Implementation Decisions

### Granular Timeouts (REL-01)
- **D-01:** Replace the flat `searxng_timeout` with four granular timeout env vars: `SEARXNG_CONNECT_TIMEOUT` (default 5.0), `SEARXNG_READ_TIMEOUT` (default 15.0), `SEARXNG_WRITE_TIMEOUT` (default 5.0), `SEARXNG_POOL_TIMEOUT` (default 5.0). Keep `SEARXNG_TIMEOUT` as a deprecated alias or remove it — since v1 hasn't shipped yet, just replace it.
- **D-02:** Construct `httpx.Timeout(connect=..., read=..., write=..., pool=...)` in `SearXNGClient.__init__`.

### Retry Logic (REL-02)
- **D-03:** Add `stamina>=25.2` as a runtime dependency. stamina wraps tenacity with sane defaults and is recommended by project research.
- **D-04:** Use `stamina.retry` decorator on `search()` and `config()` methods. Retry predicate: `httpx.ConnectError`, `httpx.ReadTimeout`, `httpx.RemoteProtocolError`, plus `httpx.HTTPStatusError` where response status is 502/503/504.
- **D-05:** Never retry 4xx. The predicate must explicitly exclude client errors.
- **D-06:** Max retries: configurable via `SEARXNG_MAX_RETRIES` (default 3). stamina handles exponential backoff + jitter automatically.

### Total-Time Budget (REL-03)
- **D-07:** Wrap each tool-level call in `asyncio.wait_for(..., timeout=SEARXNG_TOTAL_BUDGET)` so cumulative retry + upstream wall time stays bounded. Default budget: 30.0 seconds. This goes in the server.py tool functions, not in the client methods.
- **D-08:** The total budget is a separate concern from per-attempt timeouts. Per-attempt timeouts (httpx.Timeout) bound individual requests; total budget bounds the entire retry sequence.

### Follow Redirects (SEC-08)
- **D-09:** Set `follow_redirects=False` on `httpx.AsyncClient` in `SearXNGClient.__init__`. Prevents credential leakage on cross-host redirects when upstream basic auth is configured.

### Config Fields
- **D-10:** New Settings fields in config.py:
  - `searxng_connect_timeout: float = Field(default=5.0)` 
  - `searxng_read_timeout: float = Field(default=15.0)`
  - `searxng_write_timeout: float = Field(default=5.0)`
  - `searxng_pool_timeout: float = Field(default=5.0)`
  - `searxng_max_retries: int = Field(default=3)`
  - `searxng_total_budget: float = Field(default=30.0)`
- **D-11:** Remove the old `searxng_timeout: float` field since v1 hasn't shipped.

### Test Strategy
- **D-12:** Unskip the 5 retry stubs from Phase 1 in test_searxng_client.py and implement them.
- **D-13:** Add a new test for follow_redirects=False behavior.
- **D-14:** Add total budget timeout test in a new section of test_searxng_client.py or in server-level tool tests.

### Claude's Discretion
- Whether to put total budget wrapping in server.py tool functions or in a client wrapper method
- Exact stamina configuration (attempts, timeout, wait_initial, wait_max, wait_jitter)
- Whether to add a `probe()` method to SearXNGClient now (Phase 4 needs it for /readyz) — recommendation: add it now since retry logic applies to it too

</decisions>

<canonical_refs>
## Canonical References

- `.planning/research/SUMMARY.md` §Phase 4 (Client Hardening) — stamina, granular timeouts, follow_redirects
- `.planning/research/PITFALLS.md` §15 — retry blowing past client timeout; §25 — follow_redirects credential leak
- `src/mcp_searxng/searxng_client.py` — modification target
- `src/mcp_searxng/config.py` — add timeout/retry fields
- `src/mcp_searxng/server.py` — add total budget wrapping to tool functions
- `tests/test_searxng_client.py` — unskip retry stubs, add new tests

</canonical_refs>

<deferred>
## Deferred Ideas

- `probe()` method — Phase 4 will need it for /readyz. Could add here or defer.
- `timeout_limit` capping at `≤ total_budget - epsilon` — Phase 5 scope.

</deferred>

---

*Phase: 03-client-hardening*
*Context gathered: 2026-04-10*
