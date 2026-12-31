"""Every part of the converter reads the same names for a step's action."""

from __future__ import annotations

import pytest

from importobot.core.constants import STEP_DESCRIPTION_FIELD_NAMES
from importobot.core.converter import apply_conversion_suggestions
from importobot.core.field_definitions import STEP_ACTION_FIELDS
from importobot.core.templates.blueprints.utils import iter_step_text
from importobot.utils.step_comments import generate_step_comments
from importobot.utils.step_processing import extract_step_information

NAMES = [
    "step",
    "description",
    "action",
    "instruction",
    "stepDescription",
    "step_description",
]


def test_there_is_one_list() -> None:
    """The field group is built from the shared list."""
    assert STEP_DESCRIPTION_FIELD_NAMES == NAMES
    assert STEP_ACTION_FIELDS.fields == tuple(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_every_reader_knows_the_name(name: str) -> None:
    """Conversion, comments and templates find the action under each name."""
    step = {name: "Click logout", "testData": "id: out", "expectedResult": "Bye"}

    assert extract_step_information(step) == ("Click logout", "id: out", "Bye")
    assert generate_step_comments(step) == [
        "# Step: Click logout",
        "# Test Data: id: out",
        "# Expected Result: Bye",
    ]
    assert list(iter_step_text(step)) == ["Click logout", "id: out", "Bye"]


@pytest.mark.parametrize("name", NAMES)
def test_suggestions_do_not_replace_an_action(name: str) -> None:
    """An added "Perform login action" used to win over the author's own text."""
    step = {name: "Click the logout button", "testData": "id: login-menu"}
    case = {"name": "A", "description": "B", "steps": [step]}

    improved, _ = apply_conversion_suggestions(case)

    assert improved == case
