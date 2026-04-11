"""Distribution file content tests (Phase 6).

These tests verify that shipped distribution files (Dockerfile, docker-compose.yml,
searxng/settings.yml, .dockerignore, etc.) contain the required configuration for
zero-config deployment.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent

try:
    import yaml

    HAS_YAML = True
except ImportError:
    HAS_YAML = False

needs_yaml = pytest.mark.skipif(not HAS_YAML, reason="pyyaml not available")


# ---------------------------------------------------------------------------
# searxng/settings.yml
# ---------------------------------------------------------------------------


def test_settings_yml_exists():
    """DIST-02: searxng/settings.yml exists in the project root."""
    assert (PROJECT_ROOT / "searxng" / "settings.yml").is_file()


@needs_yaml
def test_settings_yml_content():
    """DIST-02: settings.yml enables JSON, disables limiter, sets secret_key from env."""
    path = PROJECT_ROOT / "searxng" / "settings.yml"
    data = yaml.safe_load(path.read_text())

    assert data.get("use_default_settings") is True
    assert "json" in data.get("search", {}).get("formats", [])
    assert data.get("server", {}).get("limiter") is False
    assert data.get("server", {}).get("public_instance") is False
    # secret_key should reference the SEARXNG_SECRET env var
    secret_key = data.get("server", {}).get("secret_key", "")
    assert "SEARXNG_SECRET" in secret_key


# ---------------------------------------------------------------------------
# .env.example
# ---------------------------------------------------------------------------


def test_env_example_has_searxng_secret():
    """DIST-03: .env.example documents SEARXNG_SECRET_KEY with generation instructions."""
    content = (PROJECT_ROOT / ".env.example").read_text()
    assert "SEARXNG_SECRET_KEY" in content
    assert "openssl rand" in content


# ---------------------------------------------------------------------------
# docker-compose.override.yml.example
# ---------------------------------------------------------------------------


@needs_yaml
def test_override_example_valid():
    """DIST-05: docker-compose.override.yml.example exists and is valid YAML."""
    path = PROJECT_ROOT / "docker-compose.override.yml.example"
    assert path.is_file()
    data = yaml.safe_load(path.read_text())
    assert isinstance(data, dict)
    assert "services" in data


@needs_yaml
def test_override_example_disables_searxng():
    """DIST-05: override file disables bundled SearXNG via replicas: 0."""
    path = PROJECT_ROOT / "docker-compose.override.yml.example"
    data = yaml.safe_load(path.read_text())
    searxng = data.get("services", {}).get("searxng", {})
    replicas = searxng.get("deploy", {}).get("replicas")
    assert replicas == 0


# ---------------------------------------------------------------------------
# docker-compose.yml (MCP healthcheck)
# ---------------------------------------------------------------------------


@needs_yaml
def test_mcp_healthcheck_uses_readyz():
    """DIST-06: mcp-searxng healthcheck probes /readyz with bearer token."""
    path = PROJECT_ROOT / "docker-compose.yml"
    data = yaml.safe_load(path.read_text())
    mcp_svc = data.get("services", {}).get("mcp-searxng", {})
    healthcheck = mcp_svc.get("healthcheck", {})
    # The test field can be a list or string; flatten to string for matching
    test_val = healthcheck.get("test", "")
    if isinstance(test_val, list):
        test_val = " ".join(str(t) for t in test_val)
    assert "/readyz" in test_val, f"healthcheck test should reference /readyz, got: {test_val}"
    assert "Bearer" in test_val or "Authorization" in test_val, (
        f"healthcheck should include Authorization/Bearer, got: {test_val}"
    )


# ---------------------------------------------------------------------------
# Dockerfile
# ---------------------------------------------------------------------------


def test_dockerfile_pinned_digest():
    """DIST-08: Dockerfile FROM line contains @sha256: for image pinning."""
    content = (PROJECT_ROOT / "Dockerfile").read_text()
    assert re.search(r"FROM\s+python:.*@sha256:", content), (
        "Dockerfile FROM line must pin the base image by digest (@sha256:...)"
    )


def test_dockerfile_uv_flags():
    """DIST-07: Dockerfile uses uv sync --frozen and --no-dev."""
    content = (PROJECT_ROOT / "Dockerfile").read_text()
    assert "uv sync" in content
    assert "--frozen" in content
    assert "--no-dev" in content


def test_dockerfile_uv_from_image():
    """DIST-07: Dockerfile copies uv from official image (not pip install uv)."""
    content = (PROJECT_ROOT / "Dockerfile").read_text()
    assert re.search(r"COPY\s+--from=ghcr\.io/astral-sh/uv", content), (
        "Dockerfile should COPY uv from ghcr.io/astral-sh/uv, not pip install"
    )


def test_dockerfile_nonroot_user():
    """DIST-10: Dockerfile creates non-root mcp user with UID 1001."""
    content = (PROJECT_ROOT / "Dockerfile").read_text()
    assert "USER mcp" in content
    assert re.search(r"useradd.*--uid\s+1001", content) or re.search(
        r"useradd.*-u\s+1001", content
    )


# ---------------------------------------------------------------------------
# .dockerignore
# ---------------------------------------------------------------------------


def test_dockerignore_excludes():
    """DIST-09: .dockerignore excludes sensitive and non-runtime files."""
    path = PROJECT_ROOT / ".dockerignore"
    assert path.is_file(), ".dockerignore must exist"
    content = path.read_text()
    for pattern in [".env", ".planning/", "tests/", ".git"]:
        assert pattern in content, f".dockerignore should exclude {pattern}"


# ---------------------------------------------------------------------------
# docker-compose.yml (SearXNG service)
# ---------------------------------------------------------------------------


@needs_yaml
def test_compose_searxng_service():
    """DIST-01: docker-compose.yml defines a searxng service."""
    path = PROJECT_ROOT / "docker-compose.yml"
    data = yaml.safe_load(path.read_text())
    services = data.get("services", {})
    assert "searxng" in services, "docker-compose.yml must define a 'searxng' service"


@needs_yaml
def test_compose_internal_network():
    """DIST-01: SearXNG is on an internal network with no host-published ports."""
    path = PROJECT_ROOT / "docker-compose.yml"
    data = yaml.safe_load(path.read_text())
    # Must define a network
    assert "networks" in data, "docker-compose.yml must define networks"

    # SearXNG service must NOT have a ports section
    searxng = data.get("services", {}).get("searxng", {})
    assert "ports" not in searxng, "searxng service must NOT have a ports: section"


@needs_yaml
def test_compose_depends_on_healthy():
    """DIST-04: mcp-searxng depends_on searxng with condition: service_healthy."""
    path = PROJECT_ROOT / "docker-compose.yml"
    data = yaml.safe_load(path.read_text())
    mcp_svc = data.get("services", {}).get("mcp-searxng", {})
    depends = mcp_svc.get("depends_on", {})
    assert "searxng" in depends, "mcp-searxng must depend on searxng"
    searxng_dep = depends["searxng"]
    assert isinstance(searxng_dep, dict), "depends_on.searxng must be a mapping with condition"
    assert searxng_dep.get("condition") == "service_healthy"


@needs_yaml
def test_compose_searxng_healthcheck():
    """DIST-04: searxng service has a healthcheck with start_period >= 60s."""
    path = PROJECT_ROOT / "docker-compose.yml"
    data = yaml.safe_load(path.read_text())
    searxng = data.get("services", {}).get("searxng", {})
    healthcheck = searxng.get("healthcheck", {})
    assert "test" in healthcheck, "searxng must have a healthcheck test"

    start_period = healthcheck.get("start_period", "0s")
    # Parse duration like "60s" or "1m"
    if isinstance(start_period, str):
        if start_period.endswith("s"):
            seconds = int(start_period[:-1])
        elif start_period.endswith("m"):
            seconds = int(start_period[:-1]) * 60
        else:
            seconds = 0
    else:
        seconds = int(start_period)
    assert seconds >= 60, f"start_period must be >= 60s, got {start_period}"


# ---------------------------------------------------------------------------
# uv.lock
# ---------------------------------------------------------------------------


def test_uv_lock_exists():
    """DIST-07: uv.lock file exists in the project root."""
    assert (PROJECT_ROOT / "uv.lock").is_file()
