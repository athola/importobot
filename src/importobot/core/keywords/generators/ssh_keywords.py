"""SSH keyword generation for Robot Framework."""

import re
import shlex
from typing import Any

from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.step_meaning import (
    denies_existence_of,
    read_check,
    refused_step,
    unconverted_step,
)
from importobot.core.keywords.step_values import find_path
from importobot.core.keywords_registry import RobotFrameworkKeywordRegistry
from importobot.utils.pattern_extraction import extract_pattern
from importobot.utils.step_comments import generate_step_comments
from importobot.utils.step_processing import (
    extract_step_information,
)
from importobot.utils.validation import (
    format_robot_framework_arguments,
    mark_imported_text,
    split_keywords,
    unmark_imported_text,
)

_SSH_COMMAND = re.compile(
    r"\bssh\s+(?P<options>(?:-\w+\s+(?:[^\s@-][^\s@]*\s+)?)*)"
    r"(?P<user>[\w.-]+)@(?P<host>[^\s,]+)",
    re.IGNORECASE,
)
# An opening brace with its sigil, and the name when it is a plain {NAME}.
_BRACE = re.compile(r"([$@&%]?)\{(?=(?:\s*([A-Za-z_][\w ]*?)\s*\})?)")
# Robot Framework fills these from the suite itself, so they can carry imported text.
_AUTOMATIC_VARIABLES = frozenset(
    f"{scope}{field}"
    for scope in ("test", "prevtest", "suite", "keyword")
    for field in (
        "name",
        "documentation",
        "tags",
        "metadata",
        "source",
        "status",
        "message",
    )
)


def _find_file(text: str) -> str:
    """Return the file a step names, with or without a label."""
    return extract_pattern(text, r"(?:file|path):\s*([^,\s]+)") or find_path(text)


def _escape_brace(match: re.Match[str]) -> str:
    """Escape a brace unless it belongs to a variable the test author defines."""
    sigil, name = match.groups()
    if name is None and not sigil:
        return match.group()
    if name and sigil in ("", "$"):
        normalized = re.sub(r"[\s_]", "", name).lower()
        if normalized not in _AUTOMATIC_VARIABLES:
            return match.group()
    # Not a backslash before the sigil: {NAME} is turned into ${NAME} later.
    return f"{sigil}\\x7b"


def _escape_for_robot(value: str) -> str:
    """Stop Robot Framework from decoding or evaluating parts of a value.

    Plain ``${NAME}`` references to the author's own variables still work.
    """
    value = unmark_imported_text(value).replace("\\", "\\\\")
    value = _BRACE.sub(_escape_brace, value)
    # Two or more spaces, or any other whitespace, could start a new argument.
    value = re.sub(r"[^\S ]", lambda m: f"\\u{ord(m.group()):04x}", value)
    return value.replace("  ", " ${SPACE}")


def _shell_quote(value: str) -> str:
    """Quote a value for the remote shell, keeping it a single Robot argument.

    A leading ``~/`` stays unquoted so the remote shell still expands it.
    """
    prefix, rest = ("~/", value[2:]) if value.startswith("~/") else ("", value)
    # Escape last: Robot decodes sequences like \x27 into a quote before the
    # command reaches the shell.
    return prefix + _escape_for_robot(shlex.quote(rest))


def _remote_command(command: str, check: str, path: str) -> str:
    """Return a remote command followed by a check that it took effect.

    Execute Command does not fail when the command does. The check names
    SSHLibrary because OperatingSystem has local keywords with the same names.
    """
    return (
        f"Execute Command    {command}\nSSHLibrary.{check}    {_escape_for_robot(path)}"
    )


class SSHKeywordGenerator(BaseKeywordGenerator):
    """Generate SSH-related Robot Framework keywords."""

    def generate_connect_keyword(self, test_data: str) -> str:
        """Generate SSH connection keywords, one per line.

        SSHLibrary takes credentials through Login, not Open Connection.
        """
        # Get keyword name from registry
        _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
            "ssh_connect"
        )

        port = extract_pattern(test_data, r"\bport\s*[:=]\s*(\d+|\$\{\w+\})")
        # An ssh command: ssh -p 2222 user@host
        ssh_match = _SSH_COMMAND.search(test_data)
        if ssh_match:
            username, host = ssh_match.group("user", "host")
            port = port or extract_pattern(ssh_match.group("options"), r"-p\s*(\d+)")
        else:
            host = extract_pattern(test_data, r"(?:host|server)\s*:\s*([^,\s]+)")
            username = extract_pattern(test_data, r"username\s*:\s*([^,\s]+)")
        password = extract_pattern(test_data, r"password\s*:\s*([^,\s]+)")
        host_and_port = re.fullmatch(r"([^:]+):(\d+)", host)
        if host_and_port:
            host = host_and_port.group(1)
            port = port or host_and_port.group(2)

        arguments = [host or "${HOST}", *([f"port={port}"] if port else [])]
        connect = format_robot_framework_arguments(keyword_name, *arguments)
        if username and password:
            login = format_robot_framework_arguments("Login", username, password)
            return f"{connect}\n{login}"
        return connect

    def generate_execute_keyword(self, test_data: str) -> str:
        """Generate SSH Execute Command keyword."""
        # Get keyword name from registry
        _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
            "ssh_execute"
        )

        command = extract_pattern(test_data, r"(?:command|cmd):\s*(.*)")

        # Use parameterized placeholder for missing commands
        if not command or command.strip() == "":
            command = "${COMMAND}"

        return f"{keyword_name}    {command}"

    def generate_file_transfer_keyword(self, test_data: str, operation: str) -> str:
        """Generate SSH file transfer keywords."""
        # Get keyword names from registry
        if operation in ("upload", "put"):
            _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
                "ssh_file_upload"
            )
        elif operation in ("download", "get"):
            _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
                "ssh_file_download"
            )
        else:
            _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
                "ssh_put_file"
            )

        # Enhanced patterns for various file path formats
        source = extract_pattern(
            test_data, r"(?:Remote\s+File\s+Path|source|from):\s*([^,\s]+)"
        ) or extract_pattern(test_data, r"(?:source|from):\s*([^,\s]+)")
        destination = extract_pattern(
            test_data,
            r"(?:Local\s+Destination\s+Path|destination|dest|to):\s*([^,\s]+)",
        ) or extract_pattern(test_data, r"(?:destination|dest|to):\s*([^,\s]+)")

        if not source:
            source = "${SOURCE_FILE}"
        if not destination:
            destination = "${DESTINATION_PATH}"

        return format_robot_framework_arguments(keyword_name, source, destination)

    def generate_remote_transfer_keyword(self, test_data: str, command: str) -> str:
        """Generate keywords that move or copy a file within the remote host."""
        source = extract_pattern(test_data, r"\b(?:source|from):\s*([^,\s]+)")
        destination = extract_pattern(
            test_data, r"\b(?:destination|dest|to):\s*([^,\s]+)"
        )
        source = source or "${SOURCE_FILE}"
        destination = destination or "${DESTINATION_PATH}"
        return _remote_command(
            f"{command} {_shell_quote(source)} {_shell_quote(destination)}",
            "File Should Exist",
            destination,
        )

    def generate_file_verification_keyword(
        self, test_data: str, should_exist: bool = True
    ) -> str:
        """Generate SSH file verification keywords."""
        file_path = _find_file(test_data) or "${FILE_PATH}"

        if should_exist:
            return format_robot_framework_arguments("File Should Exist", file_path)
        return format_robot_framework_arguments("File Should Not Exist", file_path)

    def generate_absence_keyword(self, description: str, test_data: str) -> str:
        """Generate a check that a remote file or directory does not exist.

        Returns an empty string if the description says something else.
        """
        absent = denies_existence_of(read_check(description))
        if absent == "directory":
            return self.generate_directory_operations_keyword(
                test_data, "verify_not_exists"
            )
        if absent == "file":
            return self.generate_file_verification_keyword(
                test_data, should_exist=False
            )
        return ""

    def generate_file_creation_keyword(self, test_data: str) -> str:
        """Generate keywords that create a file on the remote host."""
        path = _find_file(test_data)
        content = extract_pattern(test_data, r"(?:content|data):\s*(.+)")
        if not path:
            path, content = "${FILE_PATH}", "${CONTENT}"

        target = _shell_quote(path)
        command = (
            f"printf '%s' {_shell_quote(content)} > {target}"
            if content
            else f"touch {target}"
        )
        return _remote_command(command, "File Should Exist", path)

    def generate_file_removal_keyword(self, test_data: str) -> str:
        """Generate keywords that remove a file from the remote host."""
        path = _find_file(test_data)
        path = path or "${FILE_PATH}"
        return _remote_command(
            f"rm -f {_shell_quote(path)}", "File Should Not Exist", path
        )

    def generate_directory_operations_keyword(
        self, test_data: str, operation: str
    ) -> str:
        """Generate SSH directory operation keywords."""
        path = (
            extract_pattern(test_data, r"(?:directory|dir|path):\s*([^,\s]+)")
            or find_path(test_data)
            or "${DIRECTORY_PATH}"
        )

        if operation == "create":
            return _remote_command(
                f"mkdir -p {_shell_quote(path)}", "Directory Should Exist", path
            )
        if operation == "remove":
            return _remote_command(
                f"rmdir {_shell_quote(path)}", "Directory Should Not Exist", path
            )
        if operation == "list":
            return format_robot_framework_arguments("List Directory", path)
        if operation == "verify_exists":
            return format_robot_framework_arguments("Directory Should Exist", path)
        if operation == "verify_not_exists":
            return format_robot_framework_arguments("Directory Should Not Exist", path)
        return format_robot_framework_arguments("List Directory", path)

    def generate_interactive_shell_keyword(self, test_data: str, operation: str) -> str:
        """Generate SSH interactive shell keywords."""
        if operation == "write":
            text = extract_pattern(test_data, r"(?:text|write|send):\s*(.+)")
            if not text:
                text = "${TEXT_TO_WRITE}"
            return format_robot_framework_arguments("Write", text)
        if operation == "read":
            return "Read"
        if operation == "read_until":
            expected = extract_pattern(test_data, r"(?:until|expected):\s*(.+)")
            if not expected:
                expected = "${EXPECTED_TEXT}"
            return format_robot_framework_arguments("Read Until", expected)
        if operation == "read_until_prompt":
            return "Read Until Prompt"
        return "Read"

    def _generate_connection_keywords(self, combined: str, test_data: str) -> str:
        """Generate connection management keywords."""
        # Check for specific connection operations first
        if "switch" in combined and "connection" in combined:
            return "Switch Connection    ${CONNECTION_ALIAS}"
        if "close all" in combined or (
            "close" in combined and "all" in combined and "connection" in combined
        ):
            return "Close All Connections"
        if "disconnect" in combined or (
            "close" in combined and ("connection" in combined or "ssh" in combined)
        ):
            return "Close Connection"
        if "connect" in combined or "open" in combined:
            return self.generate_connect_keyword(test_data)
        return ""

    def _generate_authentication_keywords(self, combined: str, test_data: str) -> str:
        """Generate authentication keywords."""
        if "login" in combined:
            if "key" in combined or "public" in combined:
                username = extract_pattern(test_data, r"username:\s*([^,\s]+)")
                keyfile = extract_pattern(test_data, r"(?:key|keyfile):\s*([^,\s]+)")
                if username and keyfile:
                    return format_robot_framework_arguments(
                        "Login With Public Key", username, keyfile
                    )
                return "Login With Public Key    ${USERNAME}    ${KEYFILE}"
            username = extract_pattern(test_data, r"username:\s*([^,\s]+)")
            password = extract_pattern(test_data, r"password:\s*([^,\s]+)")
            if username and password:
                return format_robot_framework_arguments("Login", username, password)
            return "Login    ${USERNAME}    ${PASSWORD}"
        return ""

    def _generate_configuration_keywords(self, combined: str, test_data: str) -> str:
        """Generate SSH configuration keywords."""
        if "set default configuration" in combined:
            return self.generate_configuration_keyword(test_data, "default")
        if "set" in combined and "config" in combined:
            return self.generate_configuration_keyword(test_data, "client")
        return ""

    def _generate_command_execution_keywords(
        self, combined: str, test_data: str
    ) -> str:
        """Generate command execution keywords."""
        if "start" in combined and (
            "command" in combined or "background" in combined or "process" in combined
        ):
            command = extract_pattern(test_data, r"(?:command|cmd):\s*(.+)")
            if command:
                return format_robot_framework_arguments("Start Command", command)
            return "Start Command    ${COMMAND}"
        if "read" in combined and "output" in combined:
            return "Read Command Output"
        if "execute" in combined or "command" in combined:
            return self.generate_execute_keyword(test_data)
        return ""

    def _generate_file_operation_keywords(self, combined: str, test_data: str) -> str:
        """Generate file operation keywords."""
        if any(op in combined for op in ["upload", "put", "send file"]):
            return self.generate_file_transfer_keyword(test_data, "upload")
        if any(op in combined for op in ["download", "get", "receive file"]):
            return self.generate_file_transfer_keyword(test_data, "download")
        if "file should not exist" in combined:
            return self.generate_file_verification_keyword(
                test_data, should_exist=False
            )
        if "file should exist" in combined or "verify file" in combined:
            return self.generate_file_verification_keyword(test_data, should_exist=True)
        if "create file" in combined:
            return self.generate_file_creation_keyword(test_data)
        if "remove file" in combined or "delete file" in combined:
            return self.generate_file_removal_keyword(test_data)
        return ""

    def _generate_directory_keywords(self, combined: str, test_data: str) -> str:
        """Generate directory operation keywords."""
        if "create directory" in combined or "mkdir" in combined:
            return self.generate_directory_operations_keyword(test_data, "create")
        if "remove directory" in combined or "rmdir" in combined:
            return self.generate_directory_operations_keyword(test_data, "remove")
        if "list directory" in combined or "ls" in combined:
            return self.generate_directory_operations_keyword(test_data, "list")
        if "directory should exist" in combined:
            return self.generate_directory_operations_keyword(
                test_data, "verify_exists"
            )
        if "directory should not exist" in combined:
            return self.generate_directory_operations_keyword(
                test_data, "verify_not_exists"
            )
        return ""

    def _generate_shell_keywords(self, combined: str, test_data: str) -> str:
        """Generate interactive shell keywords."""
        # Check for write/send operations specifically for shell interaction
        if ("write" in combined and ("shell" in combined or "text" in test_data)) or (
            "send" in combined and "text" in test_data
        ):
            return self.generate_interactive_shell_keyword(test_data, "write")
        if "read until prompt" in combined:
            return self.generate_interactive_shell_keyword(
                test_data, "read_until_prompt"
            )
        if "read until" in combined:
            return self.generate_interactive_shell_keyword(test_data, "read_until")
        if "read" in combined and ("shell" in combined or "output" in combined):
            return self.generate_interactive_shell_keyword(test_data, "read")
        return ""

    def _generate_logging_keywords(self, combined: str, test_data: str) -> str:
        """Generate logging operation keywords."""
        if ("enable" in combined and "logging" in combined) or (
            "start" in combined and "logging" in combined
        ):
            logfile = extract_pattern(test_data, r"(?:logfile|log):\s*([^,\s]+)")
            if logfile:
                return format_robot_framework_arguments("Enable Ssh Logging", logfile)
            return "Enable Ssh Logging    ${LOGFILE}"
        if ("disable" in combined and "logging" in combined) or (
            "stop" in combined and "logging" in combined
        ):
            return "No Operation  # SSHLibrary has no keyword to stop SSH logging"
        return ""

    def generate_logging_keyword(self, description: str, test_data: str) -> str:
        """Generate the keyword for a step about SSH logging, if it is one."""
        return self._generate_logging_keywords(
            f"{description} {test_data}".lower(), test_data
        )

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for an SSH-related step."""
        lines = []

        # Add traceability comments using shared utility, apply SSH indentation
        base_comments = generate_step_comments(step)
        for comment in base_comments:
            # SSH-specific indentation: Test Data comments get 4 spaces
            if comment.startswith("# Test Data:"):
                lines.append(f"    {comment}")
            else:
                lines.append(comment)

        # Extract step information for keyword generation
        description, test_data, _ = extract_step_information(step)
        test_data = mark_imported_text(test_data)

        # Generate Robot keyword based on step content
        combined = f"{description} {test_data}".lower()

        # Try different keyword generation methods in priority order
        # More specific patterns first to avoid conflicts
        keyword = (
            refused_step(description, test_data, negatable=True)
            or self.generate_absence_keyword(description, test_data)
            or self._generate_connection_keywords(combined, test_data)
            or self._generate_authentication_keywords(combined, test_data)
            or self._generate_configuration_keywords(combined, test_data)
            or self._generate_logging_keywords(combined, test_data)
            or self._generate_shell_keywords(combined, test_data)
            or self._generate_file_operation_keywords(combined, test_data)
            or self._generate_directory_keywords(combined, test_data)
            or self._generate_command_execution_keywords(combined, test_data)
            or unconverted_step(description, test_data)
        )

        lines.extend(split_keywords(keyword))
        return lines

    def generate_configuration_keyword(self, test_data: str, config_type: str) -> str:
        """Generate SSH configuration keyword."""
        if config_type == "client":
            # Extract configuration parameters
            encoding = extract_pattern(test_data, r"encoding[:\s=]+([^,\s]+)")
            term_type = extract_pattern(test_data, r"term_type[:\s=]+([^,\s]+)")
            timeout = extract_pattern(test_data, r"timeout[:\s=]+([^,\s]+)")

            # Build Set Client Configuration with available parameters
            args = []
            if encoding:
                args.append(f"encoding={encoding}")
            if term_type:
                args.append(f"term_type={term_type}")
            if timeout:
                args.append(f"timeout={timeout}")

            if args:
                return format_robot_framework_arguments(
                    "Set Client Configuration", *args
                )
            return "Set Client Configuration"

        if config_type == "default":
            # Extract default configuration parameters
            timeout = extract_pattern(test_data, r"timeout[:\s=]+([^,\s]+)")
            prompt = extract_pattern(test_data, r"prompt[:\s=]+([^,\s]+)")

            args = []
            if timeout:
                args.append(f"timeout={timeout}")
            if prompt:
                args.append(f"prompt={prompt}")

            if args:
                return format_robot_framework_arguments(
                    "Set Default Configuration", *args
                )
            return "Set Default Configuration"

        return "Set Client Configuration"
