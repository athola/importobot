"""Utility helpers for blueprint processing."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from importobot.core.constants import (
    EXPECTED_RESULT_FIELD_NAMES,
    STEP_DESCRIPTION_FIELD_NAMES,
    TEST_DATA_FIELD_NAMES,
)
from importobot.utils.field_extraction import extract_field
from importobot.utils.validation import sanitize_test_name

Step = dict[str, Any]


def iter_step_text(step: Step) -> Iterable[str]:
    """Yield textual fields from a step in priority order."""
    fields = (
        *STEP_DESCRIPTION_FIELD_NAMES,
        *TEST_DATA_FIELD_NAMES,
        *EXPECTED_RESULT_FIELD_NAMES,
    )
    for field in fields:
        value = step.get(field)
        if isinstance(value, str):
            yield value


def format_test_name(test_case: dict[str, Any]) -> str:
    """Produce a sanitized display name for a test case."""
    return sanitize_test_name(extract_field(test_case, ["name", "title", "key"]))


def resolve_cli_command(
    test_case: dict[str, Any], context: dict[str, str] | None
) -> str:
    """Choose the CLI command identifier for a test case and context."""
    command = context["command"].strip() if context and context.get("command") else ""

    test_name = test_case.get("name", "")
    if isinstance(test_name, str) and test_name.strip():
        command = test_name.strip()

    if not command:
        return "cli-task"
    return command.lower()


def build_suite_documentation(commands: list[str]) -> str:
    """Generate a Robot Framework suite docstring covering CLI commands."""
    unique: list[str] = []
    for command in commands:
        if command not in unique:
            unique.append(command)
    if not unique:
        return "CLI task suite"
    if len(unique) == 1:
        return f"``{unique[0]}`` task suite"
    decorated = ", ".join(f"``{cmd}``" for cmd in unique)
    return f"CLI tasks: {decorated}"


__all__ = [
    "Step",
    "build_suite_documentation",
    "format_test_name",
    "iter_step_text",
    "resolve_cli_command",
]
