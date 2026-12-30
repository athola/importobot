"""Helpers for applying learned step patterns."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .expectations import render_expectation
from .registry import StepPattern

if TYPE_CHECKING:  # pragma: no cover
    from .default_builder import RenderState

__all__ = [
    "apply_pattern_generic",
]


def apply_pattern_generic(
    pattern: StepPattern,
    command_text: str,
    expected: str | None,
    state: RenderState,
    step_index: int,
    step_lines: list[str],
    *,
    replace_connection: Callable[[str, str], str],
    extract_assigned_variable: Callable[[str], str | None],
) -> list[str]:
    """Apply a learned pattern from templates."""
    command_token = command_text.split(maxsplit=1)[0] if command_text.split() else ""
    lines = step_lines.copy()

    # Apply pattern with placeholders
    for template_line in pattern.lines:
        line = template_line.replace("{{COMMAND_LINE}}", command_text)
        line = line.replace("{{COMMAND_UPPER}}", command_token.upper())
        line = line.replace("{{COMMAND}}", command_token)

        # Update connection if pattern uses connections
        if pattern.connection and "Switch Connection" in line:
            line = replace_connection(line, pattern.connection)

        lines.append(line)

        # Track output variable
        extracted_var = extract_assigned_variable(line.strip())
        if extracted_var:
            state.outputs[step_index] = extracted_var

    # Add expectation checking
    if expected and state.outputs.get(step_index):
        lines.extend(
            render_expectation(
                expected, state.outputs[step_index], step_index=step_index, state=state
            )
        )

    return lines
