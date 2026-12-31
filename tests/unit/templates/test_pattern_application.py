"""How a step pattern learned from a template is filled in."""

from __future__ import annotations

from importobot.core.templates.blueprints.default_builder import (
    RenderState,
    _apply_learned_pattern,
)
from importobot.core.templates.blueprints.registry import StepPattern


def _pattern(*lines: str, connection: str | None = None) -> StepPattern:
    return StepPattern(
        library="SSHLibrary",
        keyword="Execute Command",
        connection=connection,
        command_token="show",
        lines=list(lines),
    )


def _apply(
    pattern: StepPattern, command: str, expected: str | None = None
) -> tuple[list[str], RenderState]:
    state = RenderState()
    lines = _apply_learned_pattern(
        pattern, command, expected, state, 1, ["    # Step: 1"]
    )
    return lines, state


def test_placeholders_take_the_command_of_the_step() -> None:
    """The lines of the step stay first."""
    lines, _ = _apply(
        _pattern(
            "    Write    {{COMMAND_LINE}}",
            "    Log    {{COMMAND}} {{COMMAND_UPPER}}",
        ),
        "show version all",
    )

    assert lines == [
        "    # Step: 1",
        "    Write    show version all",
        "    Log    show SHOW",
    ]


def test_an_empty_command_leaves_no_placeholder() -> None:
    """A step may have no command."""
    lines, _ = _apply(_pattern("    Write    {{COMMAND_LINE}}{{COMMAND}}"), "")

    assert lines[-1] == "    Write    "


def test_the_learned_connection_is_used() -> None:
    """Only the line that switches the connection changes."""
    lines, _ = _apply(
        _pattern(
            "    Switch Connection    Other", "    Write    ls", connection="Target"
        ),
        "ls",
    )

    assert lines[1:] == ["    Switch Connection    Target", "    Write    ls"]


def test_expected_text_is_checked_in_the_assigned_variable() -> None:
    """The variable is also remembered for later steps."""
    pattern = _pattern("    ${out}=    Execute Command    {{COMMAND_LINE}}")

    lines, state = _apply(pattern, "show version", "contains 1.2.3")

    assert state.outputs == {1: "${out}"}
    assert "    Should Contain    ${out}    1.2.3" in lines


def test_without_a_variable_nothing_is_checked() -> None:
    """There is no output to compare the expected text with."""
    lines, state = _apply(_pattern("    Write    ls"), "ls", "contains 1.2.3")

    assert state.outputs == {}
    assert lines[-1] == "    Write    ls"
