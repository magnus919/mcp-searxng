# Feature Research: Complete /search Parameter Coverage

**Domain:** MCP wrapper around the SearXNG `/search` JSON API
**Researched:** 2026-04-09
**Confidence:** HIGH (verified against upstream source, not training data)

## Sources verified

All parameter claims below are verified against the current `searxng/searxng` master branch source (not training-data recollection):

- `searx/webadapter.py` — canonical form→SearchQuery translator (the authoritative list of what `/search` consumes per request)
- `searx/search/models.py` — `SearchQuery` dataclass (the downstream contract)
- `searx/webapp.py` — `/search` route handler + `pre_request` hook (shows that `preferences.parse_dict(request.form)` is invoked on every request, so preference keys ARE valid `/search` query params)
- `searx/preferences.py` — full `key_value_settings` dict (every preference key that becomes a valid `/search` form field)
- `searx/webutils.py::get_json_response` — authoritative JSON response shape (exactly 8 top-level keys)
- `searx/query.py` / `RawTextQuery` — in-query syntax (`!bang`, `:lang`, `<timeout>`) that is ALREADY handled via the `q` string and needs no new parameter
- `docs.searxng.org/dev/search_api.html` (cross-check)

## Context: what the existing tool already covers

From `src/mcp_searxng/server.py` lines 50-104, the current `search` tool exposes:

| Param | Type | Notes |
|-------|------|-------|
| `query` | `str` | mapped to upstream `q` |
| `categories` | `list[Category] \| None` | `Literal[...]` closed enum, 10 values |
| `engines` | `list[str] \| None` | free-form list (validated against `list_engines` at runtime by the caller) |
| `language` | `str \| None` | free-form |
| `pageno` | `int` (default `1`) | |
| `time_range` | `Literal["day", "month", "year"] \| None` | **MISSING `"week"`** — upstream also accepts it |
| `safesearch` | `Literal[0, 1, 2] \| None` | |

And `searxng_client.py` already pins `format=json` and comma-joins lists, so anything the tool adds will flow through cleanly.

---

## Feature Landscape

### Table Stakes (A Faithful `/search` Wrapper Must Have These)

These are parameters SearXNG `/search` accepts in production that AI-agent consumers will reasonably expect from a "complete" wrapper. Each has a behavioral effect on the JSON response (not HTML-template-only).

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| **Fix `time_range` to include `"week"`** | Upstream `webadapter.parse_time_range` and `SearchQuery.time_range` both accept `day/week/month/year`. Our current `Literal["day", "month", "year"]` is wrong — it silently rejects a value the backend supports. This is a bug-shaped gap, not a new feature. | LOW | Change `Literal` in `server.py` only; client is pass-through. |
| **`timeout_limit`** | Per-query upstream timeout in seconds (float). `parse_timeout` reads it; `SearchQuery.timeout_limit` passes it to engines. Lets an agent trade latency vs. completeness per call (e.g., "I need this fast, skip slow engines"). Distinct from our httpx client timeout — this is the upstream's per-engine cutoff. | LOW | `float \| None`, tool signature + pass-through in client. SearXNG also reads it from the raw `q` via `<2.5` syntax, so we must not clobber a user-embedded value; pass it through only when explicitly set. |
| **`format` handling already correct (keep pinned to `json`)** | The client already forces `format=json` — the correct behavior for a JSON wrapper. **Do not expose `format`.** | n/a | Already done. Documented here so the roadmapper doesn't re-open the question. |

**Rationale for narrowness**: Everything else on the "expected" list (plugins, engine enable/disable, autocomplete, image_proxy, theme, locale, results_on_new_tab, etc.) is either (a) a UI/preferences knob with no effect on JSON output, or (b) operator-level configuration that belongs on the SearXNG instance itself, not in per-request API calls. See Anti-Features below.

### Useful (Real-World Users Want These, Worth Exposing)

These have real behavioral effect on the JSON response and map cleanly to per-query use. Worth including in this milestone if roadmap capacity allows.

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| **`external_bang`** | `SearchQuery.external_bang` triggers a redirect to an external search engine via SearXNG's `!!bang` syntax (e.g., `!!g foo` → Google). In JSON mode, the response carries the redirect URL instead of results. An agent can use this to deliberately hand off to a specific engine. | LOW-MEDIUM | `str \| None` tool arg. HOWEVER — users can already do this inline via `query="!!g foo"` because `RawTextQuery` parses it. The explicit param is cleaner but overlaps with the `q` string. Recommend documenting the inline form in the docstring and NOT adding a param. If the roadmap disagrees, the field already exists on `SearchQuery`. |
| **Explicit `category_*` form keys** | SearXNG supports `category_general=on` / `category_news=off` as an alternative form-field-per-category syntax (`parse_category_form` handles both). Our comma-joined `categories=` already works upstream. | n/a | **Skip.** Comma-joined `categories` is the modern, documented syntax and is what the existing tool uses. The `category_*` pattern exists only for HTML form compatibility. |

### Response-Shape Documentation Gaps (Not Params — Docstring Hygiene)

The tool's docstring (which is what the LLM consumer reads) omits two keys the upstream actually returns:

| Response Key | Currently Documented? | Action |
|--------------|----------------------|--------|
| `results` | ✓ yes | keep |
| `infoboxes` | ✓ yes | keep |
| `answers` | ✓ yes | keep |
| `suggestions` | ✓ yes | keep |
| `corrections` | ✓ yes | keep |
| `unresponsive_engines` | ✓ yes | keep |
| `number_of_results` | ✓ yes | keep |
| **`query`** | ✗ **MISSING** | **Add to docstring.** `webutils.get_json_response` emits the normalized query string the backend actually ran (post-`!bang` / `:lang` parsing). Useful for an agent to confirm what ran vs. what it asked for. |

The authoritative shape from `searx/webutils.py::get_json_response`:

```python
data = {
    'query': sq.query,
    'number_of_results': rc.number_of_results,
    'results': [...],
    'answers': [...],
    'corrections': list(rc.corrections),
    'infoboxes': rc.infoboxes,
    'suggestions': list(rc.suggestions),
    'unresponsive_engines': get_translated_errors(rc.unresponsive_engines),
}
```

Exactly **8 top-level keys**, no more. Any agent guide should say this so the LLM doesn't hallucinate fields.

### Anti-Features (Commonly Requested, Correctly Out of Scope)

These feel like "but a complete wrapper should have them!" until you look at what they actually do. Each is verified against source to confirm it is not hiding per-query behavior we're missing.

| Feature | Why It Seems Good | Why It's Out | Alternative |
|---------|-------------------|--------------|-------------|
| **`enabled_plugins` / `disabled_plugins`** | Sounds like per-query plugin toggles. | Plugin identifiers are full dotted Python paths (e.g. `searx.plugins.hostnames.SXNGPlugin`) — operator-level config, not ergonomic per-query. They're cookie/preference keys processed by `Preferences.parse_dict`, not `/search` query keys. An operator who wants different plugin behavior should configure it on the SearXNG instance. | Configure on upstream `settings.yml`; use `list_engines` to confirm state. |
| **`enabled_engines` / `disabled_engines`** | Sounds like a positive counterpart to `engines`. | Same as plugins — these are preference-cookie keys for persistent user state, not per-request overrides. The upstream per-request mechanism for narrowing to specific engines IS `engines=foo,bar` (already supported) or `!foo query` inline. | Use existing `engines=[...]` arg. |
| **`autocomplete`** | "Complete wrapper should support autocomplete." | The `autocomplete` parameter on `/search` has **zero effect on the JSON response** — it only configures which engine the `/autocomplete` endpoint (a separate route) will use for completions in the HTML UI. A JSON-only wrapper calling `/search` cannot meaningfully honor it. | PROJECT.md already marks "autocomplete tool" as out of scope. Confirmed: this is not hiding inside `/search`. |
| **`image_proxy`** | "Proxy images for privacy." | Verified in source (`webapp.py` line 886): `image_proxy` only affects the HTML template renderer — it rewrites `<img src=...>` in the rendered page to route through SearXNG's own image proxy. It does NOT rewrite `img_src` / `thumbnail` in the JSON response. Exposing it via our JSON wrapper is a no-op. | PROJECT.md already marks "image_proxy tool" as out of scope. Confirmed: this is not hiding inside `/search` JSON. |
| **`theme`, `locale`, `method`, `results_on_new_tab`, `url_formatting`, `hotkeys`, `simple_style`, `center_alignment`, `advanced_search`, `query_in_title`, `search_on_category_select`, `favicon_resolver`, `doi_resolver`** | They're valid preference keys. | All are UI/template-only. Verified in `searx/preferences.py` — they're `key_value_settings` entries consumed only by HTML template rendering. JSON output ignores them. | Skip entirely. None of these belong in a JSON API wrapper. |
| **`preferences` (encoded cookie blob)** | "Lets us pre-seed all user preferences." | It's a base64-compressed URL-encoded blob of the same UI-only preference keys listed above. Zero JSON-response benefit. Also a session/cookie mechanism that doesn't fit the stateless per-request MCP tool model. | Skip. |
| **`engine_data-*` form keys** | `SearchQuery.engine_data` is a dict-of-dict field for passing engine-specific pagination cursors / state. | Parsed via `parse_engine_data` from `engine_data-<engine>-<key>=value` form fields. This is niche engine-state plumbing for e.g. cursor-based paging on specific engines. No MCP consumer is going to hand-construct cursor tokens by engine; `pageno` covers the 99% case. | Skip. If a specific engine needs cursor paging, that's a vertical-specific concern, not a general-wrapper concern. |
| **`timeout_limit` embedded in `q` via `<N`** | SearXNG lets users write `foo <2.5` to set a 2.5s upstream timeout inline. | Already supported for free — the upstream `RawTextQuery` parses the `q` string. Mentioning it in the docstring is sufficient; no new param needed IF we expose a dedicated `timeout_limit` (recommended in Useful table above). | Document both: the param and the inline syntax. |
| **`!bang` / `!!bang` / `:lang` in `q`** | "We should expose bangs as structured params." | Already supported for free. `RawTextQuery` in `searx/query.py` parses `!duckduckgo foo`, `!!g foo`, `:en foo`, etc. out of the `q` string. The current tool docstring already mentions `!bang` shortcuts. | No code change; docstring is already correct. |
| **Additional MCP tools (autocomplete, stats, engine-errors, image_proxy)** | "Complete SearXNG coverage." | **PROJECT.md out-of-scope, owner-chosen.** Reconfirmed: none of these can be emulated inside the `/search` parameter set, so there is no "stealth" way they'd creep back in via this milestone. Roadmap must not add new tools. | Operator-level concerns. Use SearXNG's web UI or direct HTTP if needed. |
| **Query post-processing (dedup, re-rank, rewrite)** | "We could improve result quality." | **PROJECT.md out-of-scope.** This server is a transparent wrapper. | Trust upstream. |

---

## Complete Enumerated Gap List (per quality-gate requirement)

All `/search` parameters that upstream accepts, with category, type suggestion, layer, and rationale. **"Missing" means not in the current tool signature.**

| # | Parameter | Status | Category | Suggested Type | Tool layer | Client layer | Rationale |
|---|-----------|--------|----------|----------------|------------|--------------|-----------|
| 1 | `q` (→ `query`) | ✓ have | — | `str` | signature | pass-through as `q` | Already correct. |
| 2 | `categories` | ✓ have | — | `list[Category] \| None` (closed `Literal`) | signature | comma-join | Already correct. Keep the `Literal` — it's canonical per `searx/engines.categories`. Runtime-validate via `list_engines` only if the instance has customized categories. |
| 3 | `engines` | ✓ have | — | `list[str] \| None` (open — engines are instance-specific) | signature | comma-join | Already correct. Cannot use `Literal` — engine set is instance-specific; callers use `list_engines` for discovery. |
| 4 | `language` | ✓ have | — | `str \| None` | signature | pass-through | Already correct. Matches `VALID_LANGUAGE_CODE` regex + `auto`; runtime-validated by SearXNG. Input-hardening milestone will add client-side regex validation. |
| 5 | `pageno` | ✓ have | — | `int` (default 1, ≥1) | signature | pass-through | Already correct. |
| 6 | `time_range` | ⚠ **PARTIAL** | **TABLE STAKES (bug-fix)** | `Literal["day", "week", "month", "year"] \| None` | **signature (add `"week"`)** | pass-through | Current `Literal["day", "month", "year"]` silently rejects `"week"`, which upstream accepts. This is a defect in the wrapper. Fix in `server.py`; no client change. |
| 7 | `safesearch` | ✓ have | — | `Literal[0, 1, 2] \| None` | signature | pass-through | Already correct. |
| 8 | `timeout_limit` | ✗ missing | **TABLE STAKES** | `float \| None` | **add to signature** | **pass-through (no transform)** | Per-query upstream timeout. Real value: lets agents cap engine latency on a per-call basis. Distinct from the httpx client read timeout (which bounds the round-trip, not the upstream's engine fanout). Upstream also reads the same field from `RawTextQuery.timeout_limit` if present in `q` — document both but do not try to merge. |
| 9 | `format` | n/a (pinned) | **OUT (correctly)** | — | don't expose | already pinned to `json` | Already done in `searxng_client.search()`. The wrapper's whole premise is JSON; exposing this would break the contract. |
| 10 | `external_bang` | ✗ missing | **NICHE (alternative exists)** | `str \| None` | optional signature param | pass-through | Works today via inline `!!bang` in `q`. Explicit param is cleaner but redundant. **Recommendation: skip the param, document the inline syntax.** |
| 11 | `engine_data-<eng>-<key>` | ✗ missing | **NICHE** | — | don't expose | — | Engine-specific cursor-paging state. No sensible MCP signature. Skip. |
| 12 | `category_<name>` (toggle form) | ✗ missing | **NICHE (alternative exists)** | — | don't expose | — | Alternative to comma-joined `categories`. The comma-joined form is canonical and already supported. Skip. |
| 13 | `enabled_plugins` / `disabled_plugins` | ✗ missing | **OUT OF SCOPE** | — | don't expose | — | Preference-cookie keys using dotted Python paths. Operator-level config. Not per-query. Skip. |
| 14 | `enabled_engines` / `disabled_engines` | ✗ missing | **OUT OF SCOPE** | — | don't expose | — | Preference-cookie keys. Positive equivalent is already covered by `engines=[...]`. Skip. |
| 15 | `autocomplete` | ✗ missing | **OUT OF SCOPE** | — | don't expose | — | Zero effect on `/search` JSON response. Only affects the separate `/autocomplete` endpoint. Skip. PROJECT.md agrees. |
| 16 | `image_proxy` | ✗ missing | **OUT OF SCOPE** | — | don't expose | — | Verified: only affects HTML template, not JSON `img_src` values. Skip. PROJECT.md agrees. |
| 17 | `theme`, `locale`, `method`, `simple_style`, `center_alignment`, `advanced_search`, `query_in_title`, `search_on_category_select`, `hotkeys`, `url_formatting`, `results_on_new_tab`, `favicon_resolver`, `doi_resolver` | ✗ missing | **OUT OF SCOPE** | — | don't expose | — | UI/template-only preference keys. Zero effect on JSON. Skip all. |
| 18 | `preferences` (encoded blob) | ✗ missing | **OUT OF SCOPE** | — | don't expose | — | Session-cookie mechanism for persisting UI preferences. Zero fit for stateless per-query API. Skip. |
| 19 | `timeout_limit` inline in `q` (`<2.5`) | ✓ works today | n/a | — | — | already works via `RawTextQuery` | Document in docstring. |
| 20 | `!bang` / `!!bang` / `:lang` inline in `q` | ✓ works today | n/a | — | — | already works via `RawTextQuery` | Docstring already mentions `!bang`; expand to mention `!!bang` and `:lang`. |

### Summary of actual changes this milestone should ship

1. **Fix `time_range` `Literal`** to `Literal["day", "week", "month", "year"]` — one-line server.py change. (Bug fix dressed up as a feature.)
2. **Add `timeout_limit: float | None = None`** parameter to the `search` tool; pass-through in the client (already `None`-drops, so no change to `searxng_client.py` is required — the generic handler already covers it).
3. **Update the `search` docstring** to:
   - Add `query` to the list of response keys documented.
   - Mention `!!bang` external-bang syntax in addition to `!bang`.
   - Mention `:lang` inline language override.
   - Mention the `<N` inline timeout syntax alongside the new `timeout_limit` parameter.
4. **Explicitly do NOT add** any of items 10-18 above. Record the rationale in code review comments or the docstring so the next person doesn't re-open them.

That's the entire gap. The search tool is closer to complete than it looks — the milestone scope is small and well-defined.

---

## Anti-Features Cross-Check vs PROJECT.md Out-of-Scope

Per the quality gate, confirm each PROJECT.md-listed out-of-scope item isn't secretly hiding as a `/search` parameter:

| PROJECT.md Out-of-Scope Item | Hiding in `/search`? | Verification |
|------------------------------|----------------------|--------------|
| "Autocomplete tool" | **No.** | `autocomplete` param on `/search` only configures the UI-bound `/autocomplete` endpoint. Zero effect on `/search` JSON response. Source: `searx/preferences.py` line 420, `searx/autocomplete.py`. |
| "Instance stats tool" | **No.** | No stats-adjacent parameter exists on `/search`. Stats live at `/stats`, `/stats/errors`, `/stats/checker` — separate routes. |
| "Image proxy tool" | **No.** | `image_proxy` param exists but only affects HTML template rendering (`searx/webapp.py` line 886 → template render context). JSON response's `img_src`/`thumbnail` fields are unchanged. |
| "Engine error stats tool" | **Partial — already covered.** | `unresponsive_engines` is ALREADY in the JSON response (and in our docstring). Per-query engine errors are covered. Global error stats live at `/stats/errors` — separate route, out of scope. |
| "Query post-processing (custom ranking, dedup, rewrite)" | **No.** | SearXNG has plugins that do some of this server-side (e.g., `hostnames` plugin), but they're configured at the instance level, not per query. No `/search` param lets a caller inject post-processing. The wrapper is transparent by construction. |
| "Alternative authentication, multi-upstream, UI, metrics, persistent state" | **No.** | None are `/search` params. |

**Result: all PROJECT.md anti-features confirmed to be cleanly out of scope. This milestone cannot accidentally implement any of them through `/search` parameter coverage.**

---

## Feature Dependencies

```
[time_range "week" fix] ──independent──> ship alone, 1-line change
                                          │
[timeout_limit param]  ──independent──> ship alone, 2-file change
                                          │
[docstring updates]    ──depends on────> the 2 above (document them at the same time)
```

### Notes

- None of these three changes depend on any other Active milestone item in PROJECT.md. They can ship in isolation.
- The **Input hardening** milestone (also in Active) SHOULD extend to any new param we add — specifically, `timeout_limit` should get an upper-bound sanity cap (e.g., ≤ upstream read timeout) during that milestone. Flag for cross-milestone awareness.
- The **Full automated test suite** milestone should include tests for: `time_range="week"` round-trip, `timeout_limit` pass-through and None-drop, and explicit tests that asserting `enabled_plugins` / `image_proxy` / `autocomplete` are **not** accepted (guard rail against future drift).

---

## MVP Definition

### Launch With (this milestone)

- [x] Existing params: `query`, `categories`, `engines`, `language`, `pageno`, `safesearch` — already shipped
- [ ] **Fix `time_range`** to include `"week"` — the current Literal is wrong
- [ ] **Add `timeout_limit: float | None = None`** — the one genuinely missing per-query parameter
- [ ] **Update docstring** to document the full response shape (add `query` key) and inline `q`-string syntax (`!bang`, `!!bang`, `:lang`, `<N`)

### Explicitly NOT in this milestone (and should never be)

- [ ] ~~`external_bang` as a dedicated parameter~~ — redundant with inline `!!bang` in `q`
- [ ] ~~`enabled_plugins` / `disabled_plugins`~~ — operator-level, not per-query
- [ ] ~~`enabled_engines` / `disabled_engines`~~ — redundant with existing `engines=[...]`
- [ ] ~~`autocomplete`, `image_proxy`, `theme`, `locale`, `method`, `results_on_new_tab`, etc.~~ — UI-only, zero JSON effect
- [ ] ~~`engine_data-*`~~ — niche engine-specific cursor plumbing
- [ ] ~~`preferences` encoded blob~~ — cookie/session mechanism
- [ ] ~~`format` exposed to callers~~ — pinned to `json` by design
- [ ] ~~Any new MCP tool~~ — PROJECT.md scoping decision

### Future Consideration (only if owner ever revisits scope)

- [ ] Per-tool `external_bang` structured parameter — pure ergonomics, skip unless a consumer actually requests it
- [ ] Exposing `engine_data` cursor plumbing for a specific high-value engine — only if that engine becomes a core use case

---

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| Fix `time_range` to accept `"week"` | MEDIUM (silently-broken value now works) | LOW (1-line change) | **P1** |
| Add `timeout_limit` param | MEDIUM (agents can cap upstream latency) | LOW (1 param + docstring; client already passes through) | **P1** |
| Docstring: add `query` response key | MEDIUM (LLM consumers get accurate shape) | LOW (docstring only) | **P1** |
| Docstring: document `!!bang`, `:lang`, `<N` inline syntax | LOW-MEDIUM (feature already works; docs make it discoverable) | LOW (docstring only) | **P1** |
| `external_bang` as dedicated param | LOW (redundant) | LOW | **P3 (skip)** |
| Anything in the Anti-Features table | negative | any | **DO NOT SHIP** |

**Priority key:**
- **P1**: Ship this milestone
- **P2**: Not applicable (no P2 items in this milestone — the gap is small)
- **P3 (skip)**: Actively decide not to ship; document why
- **DO NOT SHIP**: Would violate PROJECT.md scope

---

## Implementation Layer Map

For each change this milestone should ship, which layer of the four-layer architecture is touched:

| Change | `config.py` | `searxng_client.py` | `server.py` (tool signature + docstring) | `server.py` (middleware) |
|--------|-------------|---------------------|------------------------------------------|--------------------------|
| `time_range` adds `"week"` | — | — | **yes** (Literal) | — |
| Add `timeout_limit` param | — | — (generic `**params` handler already None-drops correctly; no new code needed) | **yes** (new param + pass to `client.search(...)`) | — |
| Docstring response shape (`query` key) | — | — | **yes** (docstring only) | — |
| Docstring `!!bang` / `:lang` / `<N` | — | — | **yes** (docstring only) | — |

**All changes land in `server.py`.** The client layer needs no code change because it already:
- drops `None` values (`searxng_client.py` lines 45-46)
- passes scalars through unchanged (line 50-51)
- pins `format=json` (line 52)

This is the design paying off — adding a per-query parameter is a one-file change.

---

## Competitor Feature Analysis

| Feature | `langchain_community.SearxSearchWrapper` | `litellm` SearXNG integration | n8n SearXNG Tool | Our Approach |
|---------|------------------------------------------|-------------------------------|------------------|--------------|
| `query` | ✓ | ✓ | ✓ | ✓ |
| `categories` | ✓ | ✓ | ✓ | ✓ (closed Literal — stricter) |
| `engines` | ✓ | ✓ | ✓ | ✓ |
| `language` | ✓ | ✓ | ✓ | ✓ |
| `pageno` | ✓ | ✓ | ✓ | ✓ |
| `time_range` | ✓ (but often outdated value set) | ✓ | ✓ | ✓ (+ fix `week`) |
| `safesearch` | ✓ | ✓ | ✓ | ✓ |
| `timeout_limit` | ✗ | ✗ | ✗ | **✓ (differentiator)** |
| `format` exposed | sometimes | no | no | no (pinned) |
| UI-only params (theme, image_proxy, etc.) | no | no | no | no ✓ |

**Takeaway:** No popular SearXNG client library exposes `timeout_limit`. Adding it is both correct (it's a legitimate upstream parameter) and mildly differentiating for agents that care about latency budgets. Everything else is parity with the ecosystem.

---

## Open questions / flags for downstream

1. **`timeout_limit` interaction with httpx timeout.** SearXNG's `timeout_limit` bounds the upstream's engine-fanout wait. Our httpx `AsyncClient` already has its own read timeout from `Settings.searxng_timeout`. If a caller passes `timeout_limit=10.0` but our httpx read timeout is 5.0, the round-trip will still time out at 5s. **Recommendation for the Input hardening milestone**: either cap incoming `timeout_limit` to `≤ settings.searxng_timeout - epsilon`, or document the interaction in the docstring. This is a policy choice, not a bug, and doesn't block this milestone from shipping the raw pass-through.

2. **Runtime validation of `categories`.** Our `Category` Literal hard-codes the 10 default categories from stock `settings.yml`. If an instance adds custom categories (SearXNG allows this), they won't be selectable through the tool. This is a known limitation, not a gap for this milestone. An ambitious future milestone could dynamically populate the Literal at startup from `/config`, but that's a refactor, not a feature, and not in scope here.

3. **`language` regex validation.** Upstream validates against `VALID_LANGUAGE_CODE` regex. The Input hardening milestone should mirror that client-side to fail fast. Not this milestone.

4. **Test assertions as guardrails.** When the Full automated test suite lands, add explicit negative tests that `enabled_plugins`, `autocomplete`, `image_proxy`, `theme`, etc. are **not** accepted parameters on the `search` tool. This protects against future drift where a well-meaning contributor adds "completeness".

---

## Sources

- [SearXNG Search API docs](https://docs.searxng.org/dev/search_api.html) — official parameter reference (cross-check)
- [searxng/searxng `searx/webadapter.py`](https://github.com/searxng/searxng/blob/master/searx/webadapter.py) — **authoritative** form→SearchQuery translator with per-parameter parsers (`parse_pageno`, `parse_lang`, `parse_safesearch`, `parse_time_range`, `parse_timeout`, `parse_category_form`, `parse_generic`, `parse_engine_data`, `get_search_query_from_webapp`)
- [searxng/searxng `searx/search/models.py`](https://github.com/searxng/searxng/blob/master/searx/search/models.py) — `SearchQuery` and `EngineRef` dataclasses; shows `time_range` Literal includes `"week"` and `timeout_limit` / `external_bang` / `engine_data` / `redirect_to_first_result` as first-class fields
- [searxng/searxng `searx/webapp.py`](https://github.com/searxng/searxng/blob/master/searx/webapp.py) — `/search` route handler (line 620) and `pre_request` hook (line 483) showing `preferences.parse_dict(request.form)` is called on every request, so preference keys are technically valid form params but have no JSON effect unless listed in `webadapter`
- [searxng/searxng `searx/webutils.py`](https://github.com/searxng/searxng/blob/master/searx/webutils.py) — `get_json_response` (line 162) — authoritative JSON response shape (8 keys: `query`, `number_of_results`, `results`, `answers`, `corrections`, `infoboxes`, `suggestions`, `unresponsive_engines`)
- [searxng/searxng `searx/preferences.py`](https://github.com/searxng/searxng/blob/master/searx/preferences.py) — `key_value_settings` dict (line 403) confirming which keys are preference-only (UI) vs. query-affecting
- [searxng/searxng `searx/query.py`](https://github.com/searxng/searxng/blob/master/searx/query.py) — `RawTextQuery` parser confirming `!bang`, `!!bang`, `:lang`, `<N` syntax is handled inside the `q` string, no separate params needed
- [searxng/searxng `searx/settings.yml`](https://github.com/searxng/searxng/blob/master/searx/settings.yml) — default plugin identifiers (confirms dotted Python paths for `enabled_plugins`/`disabled_plugins`)
- [searxng/searxng `searx/autocomplete.py`](https://github.com/searxng/searxng/blob/master/searx/autocomplete.py) — confirms `autocomplete` is a backend list for a separate endpoint, not `/search`
- LangChain, LiteLLM, n8n SearXNG integrations — competitive reference for parameter coverage

---

*Feature research for: complete /search parameter coverage*
*Researched: 2026-04-09*
*Primary finding: the milestone is smaller than it looks — 3 changes, all in `server.py`, all low-risk. The bulk of this research is negative: enumerating what should NOT be added and why, so the roadmapper can't accidentally expand scope.*
