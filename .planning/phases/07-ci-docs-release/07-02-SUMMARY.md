---
phase: 07-ci-docs-release
plan: 02
subsystem: documentation
tags: [docs, readme, changelog, security, release]
dependency_graph:
  requires: []
  provides: [public-documentation, release-checklist]
  affects: [README.md, CHANGELOG.md, SECURITY.md, CONTRIBUTING.md, RELEASING.md]
tech_stack:
  added: []
  patterns: [keep-a-changelog, github-security-advisories]
key_files:
  created:
    - CHANGELOG.md
    - SECURITY.md
    - RELEASING.md
  modified:
    - README.md
    - CONTRIBUTING.md
decisions:
  - README structured for Docker/Linux operators, not Python developers
  - CHANGELOG uses UNRELEASED date placeholder (replaced at release time)
  - SECURITY.md points to GitHub private advisories (72h response SLA)
  - RELEASING.md documents manual GHCR visibility flip (cannot be automated)
metrics:
  duration_seconds: 393
  completed: "2026-04-11T03:21:00Z"
  tasks_completed: 3
  tasks_total: 3
---

# Phase 7 Plan 2: Documentation and Release Preparation Summary

Complete public-facing documentation for v0.1.0: README rewrite with quick-start, full env var reference, threat model, and not-affiliated section; CHANGELOG, SECURITY.md, updated CONTRIBUTING.md, and release checklist.

## Task Results

### Task 1: Rewrite README.md
**Commit:** f64da61
**Status:** Complete

Full rewrite of README.md targeting Docker/Linux operators. Includes:
- Quick-start flow (clone, generate secrets, docker compose up, verify) in <5 minutes
- Complete env var reference table covering all 20+ variables from config.py and .env.example
- Threat model section: bearer entropy, Origin validation, DNS rebinding, reverse proxy, healthz vs readyz, rate limiting, query privacy, container security
- Not-affiliated section with links to ihor-sokoliuk/mcp-searxng and PyPI mcp-searxng
- stdio transport documentation with MCP_API_KEY context (TRANS-04)
- Updated tool reference: timeout_limit parameter, week in time_range, inline query syntax table, all 8 response keys
- External SearXNG instance instructions referencing docker-compose.override.yml.example

### Task 2: Create CHANGELOG.md, SECURITY.md, update CONTRIBUTING.md
**Commit:** 9fc261c
**Status:** Complete

- CHANGELOG.md in Keep a Changelog format with comprehensive v0.1.0 Added section (21 items covering all features from Phases 1-7)
- SECURITY.md with private vulnerability reporting via GitHub Security Advisories, 72h response SLA, supported versions table
- CONTRIBUTING.md updated: full dev loop (uv sync, ruff check, ruff format --check, pytest -x, docker compose), updated project layout (5 files including logging.py), removed outdated "no automated test suite" note, PR expectations now require passing CI

### Task 3: Add RELEASING.md
**Commit:** 547b248
**Status:** Complete

Release checklist documenting all manual post-merge steps for v0.1.0:
- Pre-release checklist (CI green, CHANGELOG dated, version matches pyproject.toml)
- Step-by-step: update CHANGELOG date, tag, push, wait for release workflow
- GHCR visibility flip instructions (requires GitHub UI -- cannot be automated)
- Anonymous pull verification commands for both version tag and latest
- Optional GitHub Release creation
- Post-release verification checklist

## Deviations from Plan

None -- plan executed exactly as written.

## Requirements Delivered

- DOCS-01: Quick-start documentation (<5 min clone-to-search)
- DOCS-02: Not-affiliated section with external project links
- DOCS-03: Complete env var reference (all variables documented)
- DOCS-04: Threat model section covering all security features
- DOCS-05: CHANGELOG.md in Keep a Changelog format
- DOCS-06: SECURITY.md with private vulnerability reporting
- DOCS-07: CONTRIBUTING.md with full local dev loop
- DOCS-08: Release checklist for manual post-merge steps
- TRANS-04: MCP_API_KEY behavior documented in stdio context

## Self-Check: PASSED

All 5 files verified present on disk. All 3 commit hashes verified in git log.
