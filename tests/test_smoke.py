"""Smoke test: pytest infrastructure is functional."""

from __future__ import annotations


async def test_pytest_collects_and_runs():
    """Verify pytest + pytest-asyncio auto mode works (TEST-01)."""
    assert True
