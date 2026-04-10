---
phase: 1
slug: testability-refactor-first-tests
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-04-10
---

# Phase 1 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 9.0.3 + pytest-asyncio 1.3.0 + respx 0.23.1 |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` (new — Wave 0 installs) |
| **Quick run command** | `uv run pytest tests/ -x -q` |
| **Full suite command** | `uv run pytest tests/` |
| **Estimated runtime** | ~5 seconds |

---

## Sampling Rate

- **After every task commit:** Run `uv run pytest tests/ -x -q`
- **After every plan wave:** Run `uv run pytest tests/`
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 5 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 1-01-01 | 01 | 1 | TEST-01 | — | N/A | smoke | `uv run pytest --collect-only` | ❌ W0 | ⬜ pending |
| 1-01-02 | 01 | 1 | TEST-02 | — | N/A | integration | `uv run pytest tests/test_auth_middleware.py -x` | ❌ W0 | ⬜ pending |
| 1-01-03 | 01 | 1 | TEST-03 | — | N/A | integration | `uv run pytest tests/test_searxng_client.py -x` | ❌ W0 | ⬜ pending |
| 1-02-01 | 02 | 1 | TEST-04 | T-1-01 | Timing-safe token comparison; case-insensitive scheme | unit | `uv run pytest tests/test_auth_middleware.py -x` | ❌ W0 | ⬜ pending |
| 1-02-02 | 02 | 1 | TEST-05 | — | N/A | unit | `uv run pytest tests/test_searxng_client.py -x` | ❌ W0 | ⬜ pending |
| 1-02-03 | 02 | 1 | TEST-06 | — | N/A | unit | `uv run pytest tests/test_searxng_client.py -x` | ❌ W0 | ⬜ pending |
| 1-02-04 | 02 | 1 | TEST-07 | — | N/A | unit | `uv run pytest tests/test_tools.py -x` | ❌ W0 | ⬜ pending |
| 1-03-01 | 03 | 2 | TEST-08 | — | N/A | stub | `uv run pytest tests/test_stubs.py -x` | ❌ W0 | ⬜ pending |
| 1-03-02 | 03 | 2 | TEST-09 | — | N/A | stub | `uv run pytest tests/test_stubs.py -x` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/conftest.py` — shared fixtures (settings, app, http_client)
- [ ] `tests/test_config.py` — Settings validation tests
- [ ] `tests/test_searxng_client.py` — client tests with respx
- [ ] `tests/test_auth_middleware.py` — auth middleware tests
- [ ] `tests/test_tools.py` — tool tests + guardrails
- [ ] `tests/test_stubs.py` — TEST-08 and TEST-09 skip stubs
- [ ] `pyproject.toml` `[tool.pytest.ini_options]` section (new)
- [ ] `pyproject.toml` `[project.optional-dependencies].dev` updated with pytest, pytest-asyncio, respx
- [ ] Framework install: `uv sync --extra dev`

---

## Manual-Only Verifications

*All phase behaviors have automated verification.*

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 5s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
