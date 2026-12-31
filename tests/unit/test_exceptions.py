"""Tests for the public exception hierarchy."""

import pytest

from importobot import exceptions


def test_missing_file_is_caught_by_either_name() -> None:
    """Callers may catch the library's error or the built-in one."""
    for expected in (exceptions.ImportobotError, FileNotFoundError):
        with pytest.raises(expected, match=r"suite\.json"):
            raise exceptions.FileNotFound("suite.json")
