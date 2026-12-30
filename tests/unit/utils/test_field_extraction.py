"""Tests for reading fields of test cases as text."""

from typing import Any

import pytest

from importobot import JsonToRobotConverter
from importobot.utils.field_extraction import extract_field


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("plain", "plain"),
        (5, "5"),
        ({"username": "bob", "tries": 3}, "username: bob, tries: 3"),
        ({"active": True, "note": None}, "active: true, note: null"),
        (
            {"body": {"name": "Zoë", "ids": [1, 2]}},
            'body: {"name": "Zoë", "ids": [1, 2]}',
        ),
        (["a", 2], "a, 2"),
        ([{"a": 1}, {"b": 2}], '[{"a": 1}, {"b": 2}]'),
        ([], ""),
        ({}, ""),
    ],
)
def test_structured_values_read_like_written_ones(value: Any, text: str) -> None:
    """Values that are not text become text a tester could have written."""
    assert extract_field({"testData": value}, ["test_data", "testData"]) == text


def test_structured_test_data_gives_the_keywords_its_values() -> None:
    """An object in the test data works like the same data in one line."""
    results = [
        JsonToRobotConverter().convert_json_data(
            {"testCases": [{"name": "T", "steps": [{"step": step, "testData": data}]}]}
        )
        for step in ("Connect to the ssh server",)
        for data in (
            {
                "host": "h1",
                "username": "bob",
                "password": "pw",  # pragma: allowlist secret
            },
            "host: h1, username: bob, password: pw",
        )
    ]

    assert results[0] == results[1]
    assert "    Open Connection    h1\n    Login    bob    pw\n" in results[0]
