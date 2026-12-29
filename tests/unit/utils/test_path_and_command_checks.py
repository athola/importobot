"""Path, error-message and command checks let safe input in and keep the rest out."""

import logging
import shlex
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from importobot import exceptions
from importobot.core.converter import convert_file
from importobot.security.patterns import DEFAULT_DANGEROUS_CHARS
from importobot.services.security_types import SecurityLevel, SecurityPolicy
from importobot.utils.command_security import (
    DANGEROUS_CHARACTERS,
    CommandValidationResult,
    CommandValidator,
    validate_command_safely,
)
from importobot.utils.validation import sanitize_error_message, validate_safe_path


class TestSafePath:
    """Paths are compared part by part, not as text."""

    def test_two_dots_inside_a_name_are_not_traversal(self, tmp_path: Path) -> None:
        """A file named ``a..b.json`` is an ordinary file."""
        path = tmp_path / "a..b.json"
        assert validate_safe_path(str(path)) == str(path.resolve())

    @pytest.mark.parametrize("path", ["../x", "a/../b", "a\\..\\b", "a/.."])
    def test_parent_components_stay_rejected(self, path: str) -> None:
        """A parent component is refused with either separator."""
        with pytest.raises(exceptions.ValidationError):
            validate_safe_path(path)

    def test_sibling_with_the_same_prefix_is_outside(self, tmp_path: Path) -> None:
        """``base_evil`` is not inside ``base``."""
        base = tmp_path / "base"
        with pytest.raises(exceptions.ValidationError, match="outside"):
            validate_safe_path(str(tmp_path / "base_evil" / "x"), str(base))
        assert validate_safe_path(str(base / "x"), str(base))

    def test_converts_files_named_relative_to_the_parent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """People may name their own files with ``../``."""
        (tmp_path / "in.json").write_text(
            '{"name": "T", "steps": [{"step": "Open page", "expectedResult": "ok"}]}'
        )
        work = tmp_path / "work"
        work.mkdir()
        monkeypatch.chdir(work)

        convert_file("../in.json", "../out.robot")

        assert "*** Test Cases ***" in (tmp_path / "out.robot").read_text()


@pytest.mark.parametrize(
    ("message", "leaks"),
    [
        ("No file /home/alice/secret/customers.txt here", ["customers", "secret"]),
        (r"No file C:\Users\bob\secrets.txt here", ["bob", "secrets"]),
        ("No file /tmp/session/names here", ["session", "names"]),
    ],
)
def test_whole_path_is_redacted(message: str, leaks: list[str]) -> None:
    """Nothing after the first folder survives, and the sentence does."""
    result = sanitize_error_message(message)
    assert result == "No file [REDACTED] here"
    assert not [leak for leak in leaks if leak in result]


class TestBlockPolicy:
    """The BLOCK policy checks every command in the string."""

    @pytest.mark.parametrize(
        "command",
        [
            "ls ; rm -r /home/x",
            "ls\nrm -r .",
            "ls & rm -r .",
            "ls || rm -r .",
            "cat a | nc host 80",
            "cat a > /etc/cron.d/x",
            "cat <(rm -r x)",
            "tar cf a.tar b --checkpoint-action=exec=id",
            "grep password=hunter2 f",
            "cat ../../secret",
        ],
    )
    def test_rejected(self, command: str) -> None:
        """An unchecked command or a suspicious parameter blocks the string."""
        is_safe, processed, warnings = validate_command_safely(command)
        assert (is_safe, processed) == (False, "")
        assert warnings

    @pytest.mark.parametrize(
        "command", ["ls -la", "make && make test", "cat a | grep b", "git status"]
    )
    def test_allowed(self, command: str) -> None:
        """Chains of allowed commands still pass."""
        is_safe, processed, _ = validate_command_safely(command)
        assert (is_safe, processed) == (True, command)

    def test_checkpoint_action_argument_is_rejected(self) -> None:
        """An argument that runs a program is caught in the argument list too."""
        with patch("subprocess.Popen") as popen:
            success, process, _ = CommandValidator().create_safe_process(
                "tar", ["cf", "a.tar", "b", "--checkpoint-action=exec=id"]
            )
        assert (success, process) == (False, None)
        popen.assert_not_called()

    def test_log_never_holds_the_command(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Commands carry passwords, so the log only names the program."""
        with caplog.at_level(logging.DEBUG):
            validate_command_safely("grep password=hunter2 f")
            validate_command_safely("rm -rf / hunter2")
            CommandValidator().validate_command_args("rmdir", ["hunter2"])
        assert "hunter2" not in caplog.text
        assert "COMMAND_BLOCKED" in caplog.text


REJECTED = CommandValidationResult.REJECTED
ALLOWED = CommandValidationResult.ALLOWED
MODIFIED = CommandValidationResult.MODIFIED


class TestUnknownTypes:
    """Only text can be checked, so nothing else counts as safe."""

    @pytest.mark.parametrize("policy", list(SecurityPolicy))
    @pytest.mark.parametrize("command", [["rm", "-rf", "/"], b"rm -rf /", 1])
    def test_command(self, command: Any, policy: SecurityPolicy) -> None:
        """No policy lets an unchecked command through."""
        assert CommandValidator(policy=policy).validate_command(command) == (
            REJECTED,
            "",
            [f"Command must be text, not {type(command).__name__}"],
        )

    @pytest.mark.parametrize("policy", list(SecurityPolicy))
    @pytest.mark.parametrize("args", ["-la", [["-la"]], [b"-la"], [Path("x")], None])
    def test_arguments(self, args: Any, policy: SecurityPolicy) -> None:
        """A single string would be checked letter by letter."""
        assert CommandValidator(policy=policy).validate_command_args("ls", args) == (
            REJECTED,
            "",
            ["Arguments must be a list of text"],
        )


class TestProgramsThatRunPrograms:
    """Some harmless looking tools start any program they are given."""

    @pytest.mark.parametrize(
        "command", ["awk 1 file", "sed -n 1p file", "tar cf a.tar b"]
    )
    def test_not_allowed_at_the_strict_level(self, command: str) -> None:
        """They stay available at the other levels."""
        allowed = {
            level: validate_command_safely(command, security_level=level)[0]
            for level in SecurityLevel
        }
        assert allowed == {
            SecurityLevel.STRICT: False,
            SecurityLevel.STANDARD: True,
            SecurityLevel.PERMISSIVE: True,
        }

    @pytest.mark.parametrize(
        ("program", "args"),
        [
            ("tar", ["cf", "a.tar", "b", "--checkpoint-ac=exec=id"]),
            ("tar", ["xf", "a.tar", "--to-command=id"]),
            ("tar", ["cf", "a.tar", "b", "--use-compress-program=id"]),
            ("tar", ["-cIf", "id", "a.tar", "b"]),
            ("tar", ["cIf", "id", "a.tar", "b"]),
            ("awk", ['BEGIN{system("id")}']),
            ("awk", ["-f", "program.awk"]),
            ("sed", ["1e id", "file"]),
            ("sed", ["1eid", "file"]),
            ("sed", ["s/x/id/e", "file"]),
            ("sed", ["s/x/id/ge", "file"]),
            ("sed", ["-n", "/x/e id", "file"]),
            ("sed", ["-f", "script.sed", "file"]),
            ("sort", ["--compress-program=id", "file"]),
            ("zip", ["a.zip", "b", "-T", "-TT", "id"]),
            ("zip", ["a.zip", "b", "-T", "--unzip-command", "id"]),
        ],
    )
    def test_arguments_that_run_a_program(self, program: str, args: list[str]) -> None:
        """The program is found in a string and in an argument list."""
        warning = f"Arguments of '{program}' run another program"
        validator = CommandValidator(security_level=SecurityLevel.PERMISSIVE)

        result, command, warnings = validator.validate_command_args(program, args)
        assert (result, command) == (REJECTED, "")
        assert warning in warnings

        for text in (shlex.join([program, *args]), " ".join([program, *args])):
            result, command, warnings = validator.validate_command(text)
            assert (result, command) == (REJECTED, "")
            assert warning in warnings

        result, command, warnings = validator.validate_command(f"ls ; {text}")
        assert (result, command) == (REJECTED, "")

    def test_quotes_do_not_hide_an_option(self) -> None:
        """The shell removes quotes and backslashes before the program runs."""
        for option in ('--check"point-action"=exec=id', "--checkpoint\\-action=x"):
            assert not validate_command_safely(f"tar cf a.tar b {option}")[0]

    @pytest.mark.parametrize(
        "command",
        [
            "awk -F: '{print $1}' /home/me/users.csv",
            "sed -ne 's/name/email/p' people.txt",
            "sed -i.bak 's/a/b/g' example.txt",
            "sed '/^the/d' file1example",
            "tar -czf release.tgz --exclude=IMG src",
            "tar xf INPUT.tar -C /srv",
            "sort -u names",
            "zip -r a.zip TT",
        ],
    )
    def test_ordinary_arguments_pass(self, command: str) -> None:
        """Everyday use of the same tools is not affected."""
        assert validate_command_safely(command) == (True, command, [])


class TestChainsUnderEveryPolicy:
    """WARN and SANITIZE see the same problems as BLOCK."""

    @pytest.mark.parametrize(
        ("command", "problem", "sanitized"),
        [
            ("ls ; reboot now", "'reboot' not in allowed", "ls"),
            ("ls\nreboot now", "'reboot' not in allowed", "ls"),
            ("ls & reboot now", "'reboot' not in allowed", "ls"),
            ("cat a | nc host 80", "'nc' not in allowed", "cat a"),
            ("ls || reboot now", "'reboot' not in allowed", "ls"),
            ("cat a > /srv/x", "redirects its input or output", "cat a"),
            ("cat a 2>> /srv/x", "redirects its input or output", "cat a"),
            ("cat <(reboot now)", "redirects its input or output", "cat"),
        ],
    )
    def test_reported(self, command: str, problem: str, sanitized: str) -> None:
        """WARN keeps the text, SANITIZE keeps the part before the problem."""
        expected = {
            SecurityPolicy.WARN: (ALLOWED, command),
            SecurityPolicy.SANITIZE: (MODIFIED, sanitized),
            SecurityPolicy.BLOCK: (REJECTED, ""),
        }
        for policy, outcome in expected.items():
            result, processed, warnings = CommandValidator(
                policy=policy
            ).validate_command(command)
            assert (result, processed) == outcome
            assert len([text for text in warnings if problem in text]) == 1

    @pytest.mark.parametrize("policy", [SecurityPolicy.WARN, SecurityPolicy.SANITIZE])
    def test_allowed_chain_has_no_warning(self, policy: SecurityPolicy) -> None:
        """What BLOCK accepts is not reported by the weaker policies."""
        assert CommandValidator(policy=policy).validate_command(
            "cat a | grep b && uname"
        ) == (ALLOWED, "cat a | grep b && uname", [])


class TestArgumentQuoting:
    """The returned command line means the same as the argument list."""

    def test_arguments_stay_separate(self) -> None:
        """Spaces, quotes and backslashes do not split or join arguments."""
        args = ["it's here", 'say "hi"', "back\\slash", "", "plain"]
        result, command, warnings = CommandValidator().validate_command_args(
            "grep", args
        )
        assert (result, warnings) == (ALLOWED, [])
        assert command == ("grep 'it'\"'\"'s here' 'say \"hi\"' 'back\\slash' '' plain")
        assert shlex.split(command) == ["grep", *args]

    def test_warn_policy_quotes_dangerous_arguments(self) -> None:
        """An argument that gets only a warning is still one word."""
        result, command, warnings = CommandValidator(
            policy=SecurityPolicy.WARN
        ).validate_command_args("cat", ["x; id"])
        assert (result, command) == (ALLOWED, "cat 'x; id'")
        assert warnings == ["Argument 0 contains injection character: ;"]

    def test_sanitize_policy_also_cleans_the_command(self) -> None:
        """The arguments are not appended to the original command."""
        result, command, _ = CommandValidator(
            policy=SecurityPolicy.SANITIZE
        ).validate_command_args("ls ; reboot", ["a;b"])
        assert (result, command) == (ALLOWED, "ls ab")


def test_one_list_of_dangerous_characters() -> None:
    """The validator and the security patterns escape the same characters."""
    assert list(DANGEROUS_CHARACTERS) == DEFAULT_DANGEROUS_CHARS
