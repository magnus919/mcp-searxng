# Phase 7: CI, Documentation, and Release - Context

**Gathered:** 2026-04-11
**Status:** Ready for planning
**Mode:** auto

<domain>
## Phase Boundary

Stand up GitHub Actions CI + multi-arch GHCR release pipeline, write public-facing docs, and prepare for v0.1.0 tag.

**Requirements:** CI-01 through CI-07, DOCS-01 through DOCS-08

**Note:** DOCS-08 (pushing v0.1.0 tag + GHCR visibility flip) is a manual post-merge step. This phase prepares everything so that pushing the tag triggers the release pipeline.

</domain>

<decisions>
## Implementation Decisions

### CI Workflows (CI-01 through CI-07)
- **D-01:** Create `.github/workflows/ci.yml` — runs on PR and push to main. Steps: checkout, setup-uv, uv sync, ruff check, ruff format --check, pytest, docker build (smoke, no push). All required to pass.
- **D-02:** Create `.github/workflows/release.yml` — runs on `push: tags: ['v*']`. Native arm64 runners (`ubuntu-24.04` for amd64, `ubuntu-24.04-arm` for arm64). Per-arch build + push, then merge manifest. Tags: `X.Y.Z`, `X.Y`, `latest` via docker/metadata-action.
- **D-03:** Release workflow permissions: `contents: read`, `packages: write`, `id-token: write`, `attestations: write`.
- **D-04:** Post-publish smoke test: anonymous `docker pull` + `docker run` + assert /healthz responds.
- **D-05:** Create `.github/dependabot.yml` for uv (pip), docker, github-actions ecosystems.
- **D-06:** CI compose integration test: generate secrets, `docker compose up -d`, poll /readyz, invoke search tool, assert JSON response, tear down. Single job.

### Documentation (DOCS-01 through DOCS-07)
- **D-07:** Rewrite README.md with: quick-start (clone → compose up → search in <5min), env var reference, threat model, "Not affiliated" note.
- **D-08:** Create CHANGELOG.md in Keep a Changelog format with v0.1.0 section.
- **D-09:** Create SECURITY.md with private vulnerability reporting instructions.
- **D-10:** Update CONTRIBUTING.md with local dev loop.
- **D-11:** README documents MCP_API_KEY in stdio context (TRANS-04, deferred from Phase 5).

### Release Preparation (DOCS-08)
- **D-12:** Everything must be in place so pushing `v0.1.0` tag triggers the release workflow. The actual tag push and GHCR visibility flip are manual post-merge steps documented in a release checklist.

### Claude's Discretion
- Exact README structure and content
- CI job naming
- Whether to use reusable workflows or inline steps
- Compose integration test script details

</decisions>

<deferred>
## Deferred Ideas
- None — this is the final phase
</deferred>

---

*Phase: 07-ci-docs-release*
*Context gathered: 2026-04-11*
