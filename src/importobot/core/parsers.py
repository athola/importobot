"""Implements components for parsing test files."""

import re
from collections.abc import Sequence
from typing import Any

from importobot.core.constants import (
    STEPS_FIELD_NAME,
    TEST_CASE_WRAPPER_FIELD_NAMES,
    TEST_CONTAINER_FIELD_NAMES,
)
from importobot.core.field_definitions import (
    TEST_SCRIPT_FIELDS,
    TEST_STEP_FIELDS,
    TEST_TAG_FIELDS,
    is_test_case,
)
from importobot.core.interfaces import TestFileParser

# Holds a list entry that is not a step, so that the generated test can show it
UNREADABLE_STEP_FIELD = "unreadable"

_STEP_FIELDS = frozenset(name.lower() for name in TEST_STEP_FIELDS.fields)
_SCRIPT_FIELDS = frozenset(name.lower() for name in TEST_SCRIPT_FIELDS.fields)
# Zephyr separates the lines of a plain-text script with HTML breaks
_LINE_END = re.compile(r"<br\s*/?>|\r\n?|\n", re.IGNORECASE)


def _read_steps(value: Any) -> list[dict[str, Any]]:
    """Return the steps in a list, or in text with one step per line."""
    if isinstance(value, str):
        value = _LINE_END.split(value)
    if not isinstance(value, list):
        return []

    steps: list[dict[str, Any]] = []
    for entry in value:
        if isinstance(entry, dict):
            steps.append(entry)
        elif not isinstance(entry, str):
            steps.append({UNREADABLE_STEP_FIELD: entry})
        elif entry.strip():
            steps.append({"step": entry.strip()})
    return steps


def steps_in_field(name: str, value: Any) -> list[dict[str, Any]]:
    """Return the steps held by one field of a test case."""
    name = name.lower()
    if name in _STEP_FIELDS:
        return _read_steps(value)
    if name not in _SCRIPT_FIELDS:
        return []
    if isinstance(value, dict):
        return _read_steps(value.get(STEPS_FIELD_NAME)) + _read_steps(value.get("text"))
    # "script" is usually the path of the automated test
    return _read_steps(value) if name != "script" else []


def own_steps(test_case: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the steps in the fields of a test case, not in objects below it."""
    return [
        step
        for name, value in test_case.items()
        for step in steps_in_field(name, value)
    ]


def find_tags(data: Any, skip: Sequence[Any] = ()) -> list[str]:
    """Return the tags anywhere in the data, leaving out the objects to skip."""
    tags: list[str] = []
    if any(data is item for item in skip):
        return tags
    if isinstance(data, list):
        return [tag for item in data for tag in find_tags(item, skip)]
    if isinstance(data, dict):
        for name, value in data.items():
            if name in TEST_TAG_FIELDS:
                tags.extend(_read_tags(value))
            else:
                tags.extend(find_tags(value, skip))
    return tags


def _read_tags(value: Any) -> list[str]:
    values = value if isinstance(value, list) else [value]
    # Jira and Zephyr write a priority as an object with a name
    names = [v.get("name", v) if isinstance(v, dict) else v for v in values]
    return [str(name) for name in names if name]


class GenericTestFileParser(TestFileParser):
    """A generic parser to handle various JSON test formats programmatically."""

    def find_tests(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Identify test structures within JSON data regardless of format."""
        if not isinstance(data, dict):
            return []

        tests = []

        # Strategy 1: Look for explicit test arrays
        for key, value in data.items():
            key_lower = key.lower()
            if isinstance(value, list) and key_lower in TEST_CONTAINER_FIELD_NAMES:
                tests.extend([t for t in value if isinstance(t, dict)])
            elif (
                key_lower in TEST_CASE_WRAPPER_FIELD_NAMES
                and isinstance(value, dict)
                and is_test_case(value)
            ):
                # Strategy 3: Look inside test_case/testCase key
                tests.append(value)

        # Strategy 2: Single test case (has name + steps or testScript)
        if not tests and is_test_case(data):
            tests.append(data)

        return tests

    def find_steps(self, test_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Identify step structures within the provided test data."""
        if isinstance(test_data, list):
            return [step for item in test_data for step in self.find_steps(item)]
        if not isinstance(test_data, dict):
            return []

        steps: list[dict[str, Any]] = []
        for name, value in test_data.items():
            found = steps_in_field(name, value)
            if not found and isinstance(value, dict):
                found = self.find_steps(value)
            steps.extend(found)
        return steps


__all__ = [
    "UNREADABLE_STEP_FIELD",
    "GenericTestFileParser",
    "find_tags",
    "own_steps",
    "steps_in_field",
]
