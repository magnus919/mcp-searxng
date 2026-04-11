---
phase: 07-ci-docs-release
plan: 01
subsystem: ci
tags: [github-actions, ci, release, multi-arch, dependabot, ghcr]
dependency_graph:
  requires: []
  provides: [ci-pipeline, release-pipeline, dependabot-config]
  affects: [Dockerfile, pyproject.toml, docker-compose.yml]
tech_stack:
  added: [github-actions]
  patterns: [native-arm64-runners, per-arch-build-manifest-merge, compose-integration-test]
key_files:
  created:
    - .github/workflows/ci.yml
    - .github/workflows/release.yml
    - .github/dependabot.yml
  modified: []
decisions:
  - "Compose integration asserts /readyz (not full MCP session negotiation) -- proves end-to-end stack without MCP client binary in CI"
  - "Per-arch images tagged as sha-{commit}-{arch}, then merged into semver manifests"
  - "Smoke test uses throwaway MCP_API_KEY with SEARXNG_BASE_URL pointing to nothing -- /healthz bypasses upstream check"
  - "Dependabot groups all Python deps into single PR to reduce noise"
metrics:
  duration_seconds: 351
  completed: "2026-04-11T03:11:05Z"
  tasks_completed: 2
  tasks_total: 2
  files_created: 3
  files_modified: 0
requirements:
  - CI-01
  - CI-02
  - CI-03
  - CI-04
  - CI-05
  - CI-06
  - CI-07
---

# Phase 7 Plan 1: GitHub Actions CI + Release Workflows Summary

GitHub Actions CI pipeline with lint/test/docker-build/compose-integration, multi-arch GHCR release pipeline using native arm64 runners (no QEMU), and Dependabot for pip/docker/github-actions ecosystems.

## What Was Done

### Task 1: CI workflow and Dependabot (f82a181)

Created `.github/workflows/ci.yml` with three jobs:

- **lint-test**: checkout, setup-uv, uv sync --extra dev, ruff check, ruff format --check, pytest -x --timeout=60
- **docker-build**: checkout, docker build (smoke build, no push)
- **compose-integration**: generates per-run secrets (openssl rand -hex 32), creates .env, starts full docker compose stack, polls /readyz with bearer auth for up to 120s, asserts {"status":"ok"} response, tears down with docker compose down -v. 10-minute timeout.

Created `.github/dependabot.yml` covering pip (with grouped Python deps), docker, and github-actions ecosystems on weekly schedule.

### Task 2: Release workflow (da70a4b)

Created `.github/workflows/release.yml` triggered on v* tags with:

- **build** job: matrix strategy with native runners (ubuntu-24.04 for amd64, ubuntu-24.04-arm for arm64). Each leg builds and pushes a per-arch image tagged `sha-{commit}-{arch}` to GHCR. Includes provenance:true and sbom:true for artifact attestation.
- **manifest** job: merges per-arch images into multi-arch manifests for each semver tag (X.Y.Z, X.Y, latest) using `docker buildx imagetools create`.
- **smoke-test** job: anonymous pull of :latest on both architectures, runs container with dummy env, asserts /healthz returns {"status":"ok"}.
- Permissions: contents:read, packages:write, id-token:write, attestations:write (minimum necessary).

## Decisions Made

1. **Compose integration uses /readyz assertion, not MCP tool invocation** -- MCP Streamable HTTP requires full session negotiation (Initialize -> Initialized -> tools/call). Rather than replicating this in bash, /readyz proves the entire stack works: mcp-searxng started, connected to upstream SearXNG, and SearXNGClient.probe() succeeded.

2. **Per-arch images use sha-{commit}-{arch} tags** -- avoids manifest collision during parallel builds. The manifest job merges them into the final semver tags.

3. **Smoke test uses throwaway credentials** -- MCP_API_KEY is a literal string (not a real secret) and SEARXNG_BASE_URL points to nothing. /healthz bypasses both auth and upstream checking, so this proves the container starts and serves HTTP.

4. **Dependabot groups Python deps** -- reduces PR noise by bundling all Python dependency updates into a single PR per week.

## Deviations from Plan

None -- plan executed exactly as written.

## Pre-existing Issues Noted

- `test_stdio_stdout_contains_only_jsonrpc` in tests/test_stubs.py fails (pre-existing, not caused by this plan). 94 of 95 tests pass; this stdio subprocess test appears environment-sensitive.

## Threat Mitigations Applied

| Threat ID | Mitigation |
|-----------|------------|
| T-07-01 | All third-party actions pinned to major version tags (v3, v4, v6); Dependabot watches github-actions |
| T-07-02 | Minimum-necessary permissions: contents:read, packages:write, id-token:write, attestations:write |
| T-07-03 | CI compose secrets generated per-run via openssl rand, never stored in repo secrets |
| T-07-04 | provenance:true and sbom:true on build-push-action; id-token:write enables OIDC signing |
| T-07-05 | Accepted -- Dependabot PRs grouped to reduce noise |

## Commits

| Task | Commit | Message |
|------|--------|---------|
| 1 | f82a181 | feat(07-01): add CI workflow and Dependabot configuration |
| 2 | da70a4b | feat(07-01): add multi-arch GHCR release workflow |

## Self-Check: PASSED

- [x] .github/workflows/ci.yml exists
- [x] .github/workflows/release.yml exists
- [x] .github/dependabot.yml exists
- [x] 07-01-SUMMARY.md exists
- [x] Commit f82a181 verified
- [x] Commit da70a4b verified
