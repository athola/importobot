"""Find the list that holds the steps of a test case."""

from typing import Any

from importobot.core.constants import STEPS_FIELD_NAME
from importobot.core.field_definitions import TEST_SCRIPT_FIELDS, TEST_STEP_FIELDS


def steps_container(test_case: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Return the test case's own list of steps, so that it can be changed."""
    _, script = TEST_SCRIPT_FIELDS.find_first(test_case)
    if isinstance(script, dict) and isinstance(script.get(STEPS_FIELD_NAME), list):
        steps: list[dict[str, Any]] = script[STEPS_FIELD_NAME]
        return steps
    _, steps_value = TEST_STEP_FIELDS.find_first(test_case)
    return steps_value if isinstance(steps_value, list) else None


__all__ = ["steps_container"]
