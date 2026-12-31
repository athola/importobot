"""Centralizes field definitions for test case parsing and conversion."""

from dataclasses import dataclass
from typing import Any

from importobot.core.constants import (
    EXPECTED_RESULT_FIELD_NAMES,
    STEP_DESCRIPTION_FIELD_NAMES,
    TEST_DATA_FIELD_NAMES,
)


@dataclass(frozen=True)
class FieldGroup:
    """Represents a collection of field names serving a common purpose."""

    fields: tuple[str, ...]
    description: str

    def __contains__(self, item: str) -> bool:
        """Check if a given field name exists within this group."""
        return item.lower() in (f.lower() for f in self.fields)

    def find_first(self, data: dict[str, Any]) -> tuple[str | None, Any]:
        """Find the first matching field in data and returns its name and value."""
        for field in self.fields:
            if data.get(field):
                return field, data[field]
        return None, None


# Test case field groups
TEST_NAME_FIELDS = FieldGroup(
    fields=("name", "title", "testname", "summary"),
    description="Test case name or title",
)

TEST_DESCRIPTION_FIELDS = FieldGroup(
    fields=("description", "objective", "documentation"),
    description="Test case description or documentation",
)

TEST_TAG_FIELDS = FieldGroup(
    fields=("tags", "labels", "categories", "priority"),
    description="Test categorization and tagging",
)

TEST_STEP_FIELDS = FieldGroup(
    fields=("steps", "teststeps", "test_steps", "actions"),
    description="Test execution steps",
)

# Test script structure field group
TEST_SCRIPT_FIELDS = FieldGroup(
    fields=("testScript", "test_script", "script"),
    description="Test script structure containing steps",
)

# Parameters field group
PARAMETERS_FIELDS = FieldGroup(
    fields=("parameters", "params", "variables"),
    description="Test case parameters and variables",
)

# Step field groups
STEP_ACTION_FIELDS = FieldGroup(
    fields=tuple(STEP_DESCRIPTION_FIELD_NAMES),
    description="Step action or instruction",
)

STEP_DATA_FIELDS = FieldGroup(
    fields=tuple(TEST_DATA_FIELD_NAMES),
    description="Step input data",
)

STEP_EXPECTED_FIELDS = FieldGroup(
    fields=tuple(EXPECTED_RESULT_FIELD_NAMES),
    description="Step expected result",
)

# Test structure indicators
TEST_INDICATORS = frozenset(
    [
        "name",
        "description",
        "steps",
        "teststeps",
        "test_steps",
        "testscript",
        "objective",
        "summary",
        "title",
        "testname",
        "precondition",
        "testLevel",
        "supportedPlatforms",
        "status",
        "priority",
    ]
)


def get_field_value(data: dict[str, Any], field_group: FieldGroup) -> str:
    """Extract the value from the first matching field within the specified group."""
    _, value = field_group.find_first(data)
    return str(value) if value else ""


def has_field(data: dict[str, Any], field_group: FieldGroup) -> bool:
    """Check if the provided data contains any field from the specified group."""
    return any(field in data and data[field] for field in field_group.fields)


def is_test_case(data: Any) -> bool:
    """Determine if the provided data resembles a test case structure."""
    if not isinstance(data, dict):
        return False
    return bool(TEST_INDICATORS & {key.lower() for key in data})
