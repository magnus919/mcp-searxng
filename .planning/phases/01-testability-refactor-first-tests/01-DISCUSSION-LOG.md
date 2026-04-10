# Phase 1: Testability Refactor + First Tests - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-04-10
**Phase:** 01-testability-refactor-first-tests
**Areas discussed:** Refactor strategy, Test isolation, Negative guardrails, stdio smoke test

---

## Refactor Strategy

| Option | Description | Selected |
|--------|-------------|----------|
| Lazy init | Replace module-level settings/client with get_settings()/get_client() caching functions. Tests monkey-patch or call with overrides. Minimal production code change. | ✓ |
| Factory function | Move everything into build_app(settings=None). Cleaner but bigger refactor — mcp instance moves inside the factory. | |
| Env override in conftest | Keep module-level singletons. Set test env vars before importing server. Least code change but fragile. | |

**User's choice:** Lazy init (Recommended)
**Notes:** None

### Follow-up: FastMCP instance scope

| Option | Description | Selected |
|--------|-------------|----------|
| Keep mcp at module scope | FastMCP stays at import time. Tool decorators fire at import. Only settings/client become lazy. | ✓ |
| Lazy mcp too | Also wrap FastMCP in get_mcp(). Fully deferred but bigger behavioral change. | |
| You decide | Claude picks based on FastMCP decorator pattern. | |

**User's choice:** Keep mcp at module scope (Recommended)
**Notes:** None

---

## Test Isolation

| Option | Description | Selected |
|--------|-------------|----------|
| Per-test app fixture | Function-scoped fixture resets globals, injects test Settings, yields httpx.AsyncClient. Every test gets a clean slate. | ✓ |
| Per-module shared app | Build app once per test module. Faster but shared state risk. | |
| You decide | Claude picks isolation level. | |

**User's choice:** Per-test app fixture (Recommended)
**Notes:** None

### Follow-up: Event loop mode

| Option | Description | Selected |
|--------|-------------|----------|
| auto + function scope | asyncio_mode = "auto" and function-scoped loops. Every async test gets its own loop. | ✓ |
| auto + session scope | Single event loop for whole session. Faster but riskier. | |
| You decide | Claude picks pragmatic option. | |

**User's choice:** auto + function scope (Recommended)
**Notes:** None

---

## Negative Guardrails

| Option | Description | Selected |
|--------|-------------|----------|
| Schema-level rejection | Rely on FastMCP's schema validation. Tests assert extra params return error. No application code needed. | ✓ |
| Explicit validation in tool | Add **kwargs catch or explicit checks in search() body. More visible but redundant. | |
| You decide | Claude picks based on FastMCP behavior. | |

**User's choice:** Schema-level rejection (Recommended)
**Notes:** None

---

## stdio Smoke Test

### TEST-08 handling

| Option | Description | Selected |
|--------|-------------|----------|
| Stub + skip | Write test skeleton with pytest.mark.skip. Documents contract, unskipped when Phase 5 lands. | ✓ |
| Defer entirely to Phase 5 | Don't write anything. Phase 5 owns the test. | |
| Implement minimal --stdio now | Add bare-bones flag to make test work early. Pulls Phase 5 scope forward. | |

**User's choice:** Stub + skip (Recommended)
**Notes:** None

### TEST-09 handling

| Option | Description | Selected |
|--------|-------------|----------|
| Stub + skip | Same approach for lifespan test. Phase 2 unskips when REL-04 lands. | ✓ |
| Defer to Phase 2 | Don't write TEST-09 at all in Phase 1. | |

**User's choice:** Stub + skip (Recommended)
**Notes:** None

---

## Claude's Discretion

- Test file organization and naming
- conftest.py fixture hierarchy
- respx mocking strategy (route patterns vs side effects)

## Deferred Ideas

None
