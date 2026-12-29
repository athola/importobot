"""Reported durations hold when the system clock is set back mid-operation."""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from importobot.security.security_validator import SecurityValidator
from importobot.security.template_scanner import TemplateSecurityScanner


@pytest.fixture(autouse=True)
def clock_running_backwards(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every reading of the system clock a second earlier than the last."""
    readings = itertools.count(1_000_000, -1)
    monkeypatch.setattr("time.time", lambda: float(next(readings)))


@pytest.mark.parametrize("name", ["suite.robot", "missing.robot"])
def test_scan_duration_is_not_negative(tmp_path: Path, name: str) -> None:
    """A scan reports the time it took, whether it succeeds or fails."""
    (tmp_path / "suite.robot").write_text("*** Test Cases ***\n", encoding="utf-8")

    report = TemplateSecurityScanner().scan_template_file(tmp_path / name)

    assert 0 <= report.scan_duration < 60


def test_validation_duration_is_not_negative() -> None:
    """Both validations log the time they took."""
    validator = SecurityValidator()
    logged: list[float] = []

    def record(_operation: str, _count: int, duration_ms: float, **_: Any) -> None:
        logged.append(duration_ms)

    with patch.object(validator, "log_validation_complete", side_effect=record):
        validator.validate_ssh_parameters({"command": "ls"})
        validator.validate_test_security({"steps": []})

    assert len(logged) == 2
    assert all(0 <= duration < 60_000 for duration in logged)
