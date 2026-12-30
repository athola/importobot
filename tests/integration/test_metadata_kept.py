"""What the source says about a test stays visible in the generated file."""

from __future__ import annotations

from typing import Any

import pytest
from robot.api import TestSuite

from importobot import JsonToRobotConverter

STEPS = [{"step": "Log message", "testData": "message: hi"}]
LONG = [
    "Be logged in with an administrator account for the staging environment",
    "Have an open order with at least two items in it",
]


def _convert(**fields: Any) -> tuple[str, str]:
    text = JsonToRobotConverter().convert_json_data(
        {"name": "T", "steps": STEPS, **fields}
    )
    return text, TestSuite.from_string(text).tests[0].doc


@pytest.mark.parametrize("field", ["preconditions", "requirements", "anything"])
def test_long_lists_are_kept(field: str) -> None:
    """Lists over 100 characters used to vanish, preconditions included."""
    _, doc = _convert(**{field: LONG})

    assert doc == f"Metadata: {field}: {LONG[0]}, {LONG[1]}"


def test_nested_data_is_named() -> None:
    """Large nested data is not shown, but its absence is."""
    text, doc = _convert(owner="bob", history=[{"note": line} for line in LONG])

    assert doc == "Metadata: owner: bob"
    assert "    # Not shown here: the nested data in 'history'" in text.splitlines()


@pytest.mark.parametrize("field", ["test_script", "testScript", "actions"])
def test_steps_are_not_repeated_as_metadata(field: str) -> None:
    """They are converted, so the documentation need not hold them again."""
    steps = {"steps": STEPS} if "cript" in field else STEPS

    text = JsonToRobotConverter().convert_json_data({"name": "T", field: steps})

    assert "Metadata" not in text
    assert "Not shown" not in text


def test_fields_beside_the_name_and_description_are_kept() -> None:
    """Only the text used as name or description needs no repeating."""
    _, doc = _convert(summary="Short", title="T", description="D", objective="O")

    assert doc == "D | Metadata: summary: Short | objective: O"
