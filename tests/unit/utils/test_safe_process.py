"""What the command validator starts, refuses and reports."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Iterator
from unittest.mock import Mock, patch

import pytest

from importobot.utils.command_security import (
    CommandValidationResult,
    CommandValidator,
    SecurityPolicy,
)


@pytest.fixture(name="popen")
def popen_fixture() -> Iterator[Mock]:
    """Replace Popen, so that no test starts a program."""
    with patch("importobot.utils.command_security.subprocess.Popen") as popen:
        popen.return_value.pid = 42
        yield popen


class TestCreateSafeProcess:
    """A process is started without a shell, or not at all."""

    def test_a_string_is_split_into_arguments(self, popen: Mock) -> None:
        """Quoted text stays one argument and no shell reads the command.

        GIVEN an allowed command with a quoted argument
        WHEN a process is created from the string
        THEN Popen gets the separate arguments and no shell
        """
        success, process, warnings = CommandValidator().create_safe_process(
            'grep "two words" notes.txt'
        )

        assert (success, process, warnings) == (True, popen.return_value, [])
        popen.assert_called_once_with(
            ["grep", "two words", "notes.txt"],
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def test_unsupported_options_stop_the_start(self, popen: Mock) -> None:
        """An option that would be ignored is an error instead.

        GIVEN a caller that asks for a working directory and a shell
        WHEN the process is created
        THEN nothing starts and the warning names both options
        """
        success, process, warnings = CommandValidator().create_safe_process(
            "ls", shell=True, cwd="/tmp"
        )

        assert (success, process) == (False, None)
        assert "['cwd', 'shell']" in warnings[-1]
        popen.assert_not_called()

    def test_a_failed_start_is_reported(self, popen: Mock) -> None:
        """A program that cannot start is a warning, not an exception.

        GIVEN an allowed program that is not installed
        WHEN the process is created
        THEN the caller gets no process and the reason
        """
        popen.side_effect = FileNotFoundError("no such program")

        success, process, warnings = CommandValidator().create_safe_process("ls", [])

        assert (success, process) == (False, None)
        assert warnings == ["Failed to create process: no such program"]


class TestSuspiciousCommands:
    """Allowed programs are still refused when their arguments look dangerous."""

    @pytest.mark.parametrize(
        ("command", "finding"),
        [
            ("cat /etc/hosts | grep x", "sensitive path chained execution"),
            ("cat /proc/1/maps | grep x", "/proc access with piping"),
            ("ping host:4444", "suspicious port 4444"),
            ("cat ../secret", "path traversal sequence"),
        ],
    )
    def test_the_finding_is_named(self, command: str, finding: str) -> None:
        """The default policy refuses the command and says why.

        GIVEN a command whose program is allowed
        WHEN its arguments match a suspicious pattern
        THEN it is rejected, nothing of it is returned and the finding is named
        """
        result, processed, warnings = CommandValidator().validate_command(command)

        assert (result, processed) == (CommandValidationResult.REJECTED, "")
        assert f"Suspicious parameter detected: {finding}" in warnings

    @pytest.mark.parametrize("argument", ["../../secret", "..\\..\\secret"])
    def test_traversal_in_an_argument_is_refused(self, argument: str) -> None:
        """Both kinds of slash can lead out of a directory.

        GIVEN an argument that climbs out of its directory
        WHEN the arguments are validated
        THEN they are rejected
        """
        result, _, warnings = CommandValidator().validate_command_args(
            "cat", [argument]
        )

        assert result is CommandValidationResult.REJECTED
        assert any("contains path traversal" in warning for warning in warnings)


class TestEscapePolicy:
    """The legacy policy lets a command through only as harmless text."""

    @pytest.mark.parametrize(
        "command",
        ["cat /proc/1/maps | grep x", "echo $(id)", "true && id", "echo `id`"],
    )
    def test_no_operator_stays_active(self, command: str) -> None:
        """A shell would read every operator as plain text.

        GIVEN a command that chains or substitutes another one
        WHEN the escape policy handles it
        THEN each shell operator has a backslash before it
        """
        validator = CommandValidator(policy=SecurityPolicy.ESCAPE)

        _, escaped, warnings = validator.validate_command(command)

        previous = " " + escaped
        assert all(
            previous[position] == "\\"
            for position, char in enumerate(escaped)
            if char in "|&$`;"
        )
        assert escaped != command
        assert any("characters escaped" in warning for warning in warnings)

    def test_a_harmless_command_is_unchanged(self) -> None:
        """Escaping is reported only where it changed something.

        GIVEN a suspicious command without any shell operator
        WHEN the escape policy handles it
        THEN it is returned as it was, with the finding alone
        """
        validator = CommandValidator(policy=SecurityPolicy.ESCAPE)

        result, escaped, warnings = validator.validate_command("ping host:4444")

        assert (result, escaped) == (CommandValidationResult.ALLOWED, "ping host:4444")
        assert warnings == ["Suspicious parameter detected: suspicious port 4444"]


@pytest.mark.parametrize(("enabled", "count"), [(True, 1), (False, 0)])
def test_audit_logging_can_be_turned_off(
    enabled: bool, count: int, caplog: pytest.LogCaptureFixture
) -> None:
    """The setting for the audit log is obeyed.

    GIVEN a validator with audit logging on or off
    WHEN it refuses a command
    THEN the refusal is logged once or not at all
    """
    validator = CommandValidator(enable_audit_logging=enabled)

    with caplog.at_level(logging.WARNING, logger="importobot"):
        validator.validate_command("rm -rf /")

    assert caplog.text.count("COMMAND_BLOCKED") == count
