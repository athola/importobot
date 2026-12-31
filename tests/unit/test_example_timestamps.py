"""The timestamp helper that the example suites use."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(scope="module")
def timestamps() -> Any:
    """Load the helper, which is not part of a package."""
    path = Path(__file__).parents[2] / "examples/resources/libraries/timestamps.py"
    spec = importlib.util.spec_from_file_location("timestamps", path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("2025-01-31 10:20:30.123456789 +0000", "2025-01-31 10:20:31.5 +0000"),
        ("2025-01-31 10:20:30 +0000", "2025-01-31 10:20:30.9 +0000"),
        ("2025-01-31 10:20:30.1 +0100", "2025-01-31 09:20:30.1 +0000"),
    ],
    ids=["nanoseconds", "no-nanoseconds", "other-zone"],
)
def test_close_timestamps_pass(timestamps: Any, first: str, second: str) -> None:
    """Equal times in other notations count as equal."""
    timestamps.compare_timestamps(first, second, 2)


def test_distant_timestamps_fail(timestamps: Any) -> None:
    """The same clock time in another zone is another time."""
    with pytest.raises(ValueError, match="exceeded"):
        timestamps.compare_timestamps(
            "2025-01-31 10:20:30.1 +0100", "2025-01-31 10:20:30.1 +0000", 5
        )
