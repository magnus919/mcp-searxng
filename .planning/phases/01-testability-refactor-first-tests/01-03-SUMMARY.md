---
phase: 01-testability-refactor-first-tests
plan: 03
subsystem: test-stubs
tags: [testing, skip-stubs, phase-verification]
dependency_graph:
  requires: [auth-tests, client-tests, tool-guardrail-tests]
  provides: [TEST-08-stub, TEST-09-stub, phase-1-complete]
  affects: []
tech_stack:
  added: []
  patterns: [pytest-mark-skip-with-reason]
key_files:
  created:
    - tests/test_stubs.py
  modified: []
decisions:
  - "TEST-08 and TEST-09 are empty-body skip stubs with detailed docstring contracts -- intentionally vacuous so unskipping without implementation produces a visible pass-but-empty test, not a hidden failure"
metrics:
  duration: "~1 minute"
  completed: "2026-04-10T16:28:00Z"
  tasks_completed: 1
  tasks_total: 1
  files_created: 1
  files_modified: 0
---

# Phase 01 Plan 03: TEST-08/TEST-09 Skip Stubs + Phase Verification Summary

Added two pytest.mark.skip stubs documenting behavioral contracts for stdio stdout cleanliness (TEST-08, Phase 5 dependency) and SearXNGClient.aclose() lifespan hook (TEST-09, Phase 2 dependency); full suite verification confirms Phase 1 complete with 20 passed, 9 skipped, 0 failures.

## Changes Made

### Task 1: Create TEST-08 and TEST-09 skip stubs + full suite verification

**tests/test_stubs.py (2 skip stubs):**
- `test_stdio_stdout_contains_only_jsonrpc` -- TEST-08: skip stub documenting the stdio stdout cleanliness contract (depends on TRANS-01/TRANS-02, Phase 5)
- `test_aclose_fires_on_shutdown` -- TEST-09: skip stub documenting the aclose lifespan hook contract (depends on REL-04, Phase 2)

Both stubs have detailed docstrings describing the exact behavioral contract to be verified when their dependencies land. The test bodies are intentionally empty -- the skip marker prevents execution.

## Verification Results

| Check | Result |
|-------|--------|
| `ruff check tests/test_stubs.py` | All checks passed |
| `ruff format --check tests/test_stubs.py` | 1 file already formatted |
| `ruff check .` | All checks passed |
| `pytest tests/ -v` | 20 passed, 9 skipped |

### Full Suite Breakdown

| Test File | Passed | Skipped |
|-----------|--------|---------|
| test_auth_middleware.py | 10 | 0 |
| test_searxng_client.py | 7 | 7 |
| test_smoke.py | 1 | 0 |
| test_stubs.py | 0 | 2 |
| test_tools.py | 2 | 0 |
| **Total** | **20** | **9** |

### Phase 1 Success Criteria Verification

| Criterion | Status |
|-----------|--------|
| `uv run pytest` runs to completion with all tests passing | VERIFIED -- 20 passed, 9 skipped, 0 failures |
| Fresh SearXNGClient per test without event loop errors | VERIFIED -- test_searxng_client.py creates client per test |
| Auth middleware tests cover missing/malformed/wrong/case variants | VERIFIED -- 10 tests in test_auth_middleware.py |
| Negative guardrail tests reject forbidden params | VERIFIED -- 2 tests in test_tools.py |
| Subprocess test for --stdio is a skip stub | VERIFIED -- TEST-08 in test_stubs.py |

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

1. **Empty-body skip stubs**: Both TEST-08 and TEST-09 have empty function bodies (only a docstring). This is intentional: the docstring serves as the contract specification, and the skip marker prevents execution. When the dependency phases land, the stubs will be filled in and unskipped.

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | ec6492e | test(01-03): add TEST-08/TEST-09 skip stubs, verify full suite |

## Requirements Addressed

- **TEST-08**: Skip stub created with contract for stdio stdout cleanliness (Phase 5 dependency)
- **TEST-09**: Skip stub created with contract for aclose lifespan hook (Phase 2 dependency)

## Self-Check: PASSED

All 1 claimed file exists on disk. Commit ec6492e verified in git log.
