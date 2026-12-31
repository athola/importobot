"""Helpers for rendering default CLI task sections."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from importobot.core.keywords.base_generator import render_documentation, render_tags
from importobot.core.parsers import find_tags
from importobot.utils.validation import sanitize_robot_string

from .registry import get_suite_settings
from .utils import (
    build_suite_documentation as _build_suite_documentation,
)
from .utils import (
    format_test_name as _format_test_name,
)

__all__ = [
    "build_suite_documentation",
    "format_test_name",
    "render_test_documentation",
    "render_test_metadata",
    "render_test_settings",
]


build_suite_documentation = _build_suite_documentation
format_test_name = _format_test_name


def render_test_settings(
    suite_doc: str, resource_imports: list[str], libraries: Collection[str] = ()
) -> list[str]:
    """Render the Settings section for command execution tests.

    Uses learned Suite Setup/Teardown from templates if available,
    otherwise uses minimal generic defaults.

    Args:
        suite_doc: Documentation string for the suite
        resource_imports: List of resource file paths to import
        libraries: Libraries to import in addition to SSHLibrary

    Returns:
        List of lines for the Settings section
    """
    lines: list[str] = []
    lines.append("*** Settings ***")
    lines.append(f"Documentation       {suite_doc}")
    lines.append("")
    lines.append("# ``SSHLibrary`` keywords:")
    lines.append("# ``Close All Connections``")
    lines.append("# ``Switch Connection``")
    lines.append("# ``Read Until Regexp``")
    lines.append("# ``Write``")
    lines.append("Library             SSHLibrary")
    lines.extend(
        f"Library             {library}"
        for library in sorted(set(libraries) - {"SSHLibrary"})
    )

    if resource_imports:
        lines.append("# Resource imports discovered from templates:")
        lines.extend(
            f"Resource            {resource_path}" for resource_path in resource_imports
        )
    else:
        lines.append(
            "# No resource imports discovered; add Robot resources via "
            "--robot-template."
        )
    lines.append("")

    # Use learned suite settings if available
    suite_settings = get_suite_settings()

    if suite_settings and suite_settings.has_setup_keywords():
        # Use learned setup/teardown from customer templates
        if suite_settings.suite_setup:
            lines.extend(suite_settings.suite_setup)
        if suite_settings.suite_teardown:
            lines.extend(suite_settings.suite_teardown)
        if suite_settings.test_setup:
            lines.extend(suite_settings.test_setup)
        if suite_settings.test_teardown:
            lines.extend(suite_settings.test_teardown)
    else:
        # Default to minimal generic teardown
        lines.append("# No Suite Setup/Teardown learned from templates.")
        lines.append("# Provide --robot-template with your infrastructure keywords.")
        lines.append("")
        lines.append("# Generic SSHLibrary teardown:")
        lines.append("Suite Teardown      Close All Connections")

    lines.append("")
    lines.append("")
    return lines


def render_test_documentation(test_case: dict[str, Any], command: str) -> str:
    """Generate documentation string for a command execution test."""
    objective = (
        test_case.get("objective")
        or test_case.get("summary")
        or test_case.get("description")
    )
    default_text = objective or test_case.get("name") or f"``{command}`` task"
    test_doc = sanitize_robot_string(default_text)
    if not test_doc:
        test_doc = f"``{command}`` task"
    return test_doc


def render_test_metadata(test_case: dict[str, Any], command: str) -> list[str]:
    """Render metadata fields for a command execution test."""
    lines = render_documentation(test_case)
    if not any("[Documentation]" in line for line in lines):
        test_doc = render_test_documentation(test_case, command)
        lines.insert(0, f"    [Documentation]    {test_doc}")

    tags = render_tags(
        [*find_tags(test_case), *find_tags({"tags": test_case.get("category")})]
    )
    if tags:
        lines.append(f"    [Tags]    {tags}")
    return lines
