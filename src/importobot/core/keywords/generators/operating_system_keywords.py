"""Operating System keyword generation for Robot Framework."""

import os
import re
from typing import Any, ClassVar

from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.step_meaning import refused_step
from importobot.utils.pattern_extraction import extract_pattern
from importobot.utils.step_processing import extract_step_information
from importobot.utils.validation.robot_validation import split_shell_words

# Characters a shell gives a meaning to
_SHELL_SYNTAX = re.compile(r"[|&;<>*?`'\"\\]|\$\(")
# The same outside of a URL, where & and ? are ordinary
_NEEDS_SHELL = re.compile(r"[|;<>`]|&&|\s&|\$\(")

_COMMAND_LABEL = re.compile(r"\s*(?:command|cmd)\s*:\s*", re.IGNORECASE)
# Command names that are also ordinary words, or appear in sentences about them
_ORDINARY_WORDS = frozenset(
    {"cat", "curl", "date", "hash", "head", "ping", "sort", "stat", "tail", "top"}
    | {"touch", "wget"}
)
# An option, a path, an address or a host: what follows those as commands
_COMMAND_ARGUMENT = re.compile(r"\s(?:-|\S*[/\\.$*]\S|localhost\b)")

_SAFE_DEFAULT_ROOT = os.path.join(os.path.expanduser("~"), "importobot")


def _safe_home_path(name: str) -> str:
    """Return a predictable, non-world-writable default path."""
    cleaned = name.lstrip("/\\")
    return os.path.join(_SAFE_DEFAULT_ROOT, cleaned) if cleaned else _SAFE_DEFAULT_ROOT


class OperatingSystemKeywordGenerator(BaseKeywordGenerator):
    """Generate OperatingSystem library Robot Framework keywords."""

    BINARY_EXTENSIONS: ClassVar[set[str]] = {
        ".zip",
        ".tar",
        ".gz",
        ".rar",
        ".7z",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".ico",
        ".tif",
        ".tiff",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".exe",
        ".dll",
        ".so",
        ".o",
        ".class",
        ".jar",
        ".war",
        ".ear",
        ".pyc",
        ".db",
        ".sqlite",
        ".mdb",
        ".iso",
        ".img",
        ".bin",
        ".dat",
    }

    # What each command does with one path. With options, several paths or shell
    # syntax the command itself is run instead.
    COMMAND_TO_KEYWORD: ClassVar[dict[str, str]] = {
        "cat": "Get File",
        "ls": "List Directory",
        "mkdir": "Create Directory",
        "rmdir": "Remove Directory",
        "touch": "Touch",
        "rm": "Remove File",
    }
    # Commands that take sources and a destination
    COPY_COMMANDS: ClassVar[dict[str, tuple[str, str]]] = {
        "cp": ("Copy File", "Copy Files"),
        "mv": ("Move File", "Move Files"),
    }
    KNOWN_KEYWORDS: ClassVar[frozenset[str]] = frozenset(
        {
            "should be equal",
            "should contain",
            "create file",
            "get file",
            "log",
            "input text",
            "input password",
            "click button",
            "page should contain",
        }
    )
    NETWORK_COMMANDS: ClassVar[frozenset[str]] = frozenset({"curl", "wget"})
    SIMPLE_COMMANDS: ClassVar[frozenset[str]] = frozenset(
        {
            "awk",
            "blake2bsum",
            "chmod",
            "chown",
            "date",
            "df",
            "du",
            "echo",
            "grep",
            "hash",
            "head",
            "md5sum",
            "netstat",
            "ping",
            "ps",
            "pwd",
            "sed",
            "sha1sum",
            "sha256sum",
            "sha512sum",
            "shasum",
            "sort",
            "tail",
            "top",
            "uname",
            "uniq",
            "wc",
            "whoami",
        }
    )

    @classmethod
    def is_command(cls, text: str) -> bool:
        """Tell whether the text is a command, and not a sentence with its name."""
        label = _COMMAND_LABEL.match(text)
        command = text[label.end() :] if label else text.strip()
        name = command.split(maxsplit=1)[0] if command else ""
        known = (
            cls.SIMPLE_COMMANDS
            | cls.NETWORK_COMMANDS
            | cls.COMMAND_TO_KEYWORD.keys()
            | cls.COPY_COMMANDS.keys()
            | {"stat", "truncate"}
        )
        if name not in known:
            return False
        if label or name not in _ORDINARY_WORDS:
            return True
        return bool(_COMMAND_ARGUMENT.search(command))

    def generate_command_keyword(self, test_data: str) -> str:
        """Generate appropriate command execution keyword."""
        # First try to extract from "command:" or "cmd:" patterns
        command = extract_pattern(test_data, r"(?:command|cmd):\s*(.+)")

        # If no command pattern found, treat the entire test_data as the command
        if not command:
            # Clean up the test data and use it as the command
            command = test_data.strip()
            # Remove common prefixes that aren't part of the actual command
            command = _COMMAND_LABEL.sub("", command)

        # If still no command, use a placeholder
        if not command:
            command = "${command}"

        # Determine which library to use based on command characteristics
        return self._choose_command_library(command)

    def _check_known_keywords(self, command: str) -> str | None:
        """Return a command that is already a Robot Framework keyword call."""
        cells = re.split(r"\s{2,}", command.strip())
        if len(cells) > 1 and cells[0].lower() in self.KNOWN_KEYWORDS:
            return "    ".join(cells)
        return None

    def _map_file_command(self, command: str) -> str | None:
        """Return the library keyword for a simple file command."""
        if _SHELL_SYNTAX.search(command):
            return None
        name, *args = command.split()
        if any(arg.startswith("-") for arg in args):
            return None

        if name in self.COPY_COMMANDS and len(args) > 1:
            single, several = self.COPY_COMMANDS[name]
            return "    ".join([single if len(args) == 2 else several, *args])

        keyword = self.COMMAND_TO_KEYWORD.get(name)
        if keyword == "List Directory" and not args:
            return "List Directory    ."
        if keyword is None or len(args) != 1:
            return None
        extension = os.path.splitext(args[0])[1].lower()
        if keyword == "Get File" and extension in self.BINARY_EXTENSIONS:
            keyword = "Get Binary File"
        return f"{keyword}    {args[0]}"

    def _handle_network_commands(self, command: str) -> str | None:
        """Pass the arguments of network commands on without a shell."""
        if _NEEDS_SHELL.search(command):
            return None
        try:
            parts = split_shell_words(command)
        except ValueError:
            return None
        # An equals sign would make it a setting of Run Process
        arguments = [part.replace("=", "\\=") for part in parts]
        return "    ".join(["Run Process", *arguments])

    def _handle_complex_commands(self, command: str, command_lower: str) -> str | None:
        """Use Run Process for complex scenarios requiring process management."""
        process_scenarios = [
            # Long-running or interactive commands
            "&" in command,  # Background processes
            ">" in command and "|" in command,  # Complex piping/redirection
            "&&" in command or "||" in command,  # Command chaining
            command.count("|") > 1,  # Multiple pipes
            # Commands that typically require process interaction
            any(
                cmd in command_lower
                for cmd in [
                    "python",
                    "node",
                    "java",
                    "npm",
                    "yarn",
                    "docker",
                    "kubectl",
                ]
            ),
            # Commands with complex arguments (only for non-simple commands)
            len(command.split()) > 5,  # Many arguments might need careful handling
        ]

        if any(process_scenarios):
            escaped = command.replace("=", "\\=")
            return f"Run Process    {escaped}    shell=True"
        return None

    def _choose_command_library(self, command: str) -> str:
        """Choose between OperatingSystem.Run and Run Process based on command needs."""
        # Line continuations only format the command
        command = re.sub(r"\\{1,2}\s*\n\s*", " ", command)
        name = command.split()[0]

        known_keyword = self._check_known_keywords(command)
        if known_keyword:
            return known_keyword
        mapped = self._map_file_command(command)
        if mapped:
            return mapped
        if name in self.NETWORK_COMMANDS:
            network = self._handle_network_commands(command)
            if network:
                return network
        if name in self.SIMPLE_COMMANDS:
            return f"Run    {command}"
        return self._handle_complex_commands(command, command.lower()) or (
            f"Run    {command}"
        )

    def generate_file_operation_keyword(self, description: str, test_data: str) -> str:
        """Generate file operation keywords."""
        desc_lower = description.lower()

        # File creation
        if "create" in desc_lower and "file" in desc_lower:
            return self.generate_create_file_keyword(test_data)

        # File reading
        if (
            any(word in desc_lower for word in ["read", "get", "cat", "view"])
            and "file" in desc_lower
        ):
            return self.generate_get_file_keyword(test_data)

        # File copying
        if "copy" in desc_lower and "file" in desc_lower:
            return self.generate_copy_file_keyword(test_data)

        # File removal
        if (
            any(word in desc_lower for word in ["remove", "delete", "rm"])
            and "file" in desc_lower
        ):
            return self.generate_remove_file_keyword(test_data)

        # Default to generic file operation
        return f"Run    {test_data}"

    def generate_create_file_keyword(self, test_data: str) -> str:
        """Generate Create File keyword."""
        # Extract file path and content
        path = extract_pattern(test_data, r"(?:file|path):\s*([^\s,]+)")
        content = extract_pattern(test_data, r"(?:content|text|data):\s*(.+)")

        if not path:
            path = _safe_home_path("test_file.txt")
        if not content:
            content = "Default content"

        return f"Create File    {path}    {content}"

    def generate_get_file_keyword(self, test_data: str) -> str:
        """Generate Get File keyword."""
        path = extract_pattern(test_data, r"(?:file|path):\s*([^\s,]+)")

        if not path:
            # Try to extract file path from the data
            path_match = re.search(
                r"([^\s]+\.txt|[^\s]+\.log|[^\s]+\.json|/[^\s]+)", test_data
            )
            if path_match:
                path = path_match.group(1)
            else:
                path = _safe_home_path("test_file.txt")

        return f"Get File    {path}"

    def generate_copy_file_keyword(self, test_data: str) -> str:
        """Generate Copy File keyword."""
        source = extract_pattern(test_data, r"(?:source|from):\s*([^\s,]+)")
        dest = extract_pattern(test_data, r"(?:dest|destination|to):\s*([^\s,]+)")

        if not source:
            source = _safe_home_path("source.txt")
        if not dest:
            dest = _safe_home_path("destination.txt")

        return f"Copy File    {source}    {dest}"

    def generate_remove_file_keyword(self, test_data: str) -> str:
        """Generate Remove File keyword."""
        path = extract_pattern(test_data, r"(?:file|path):\s*([^\s,]+)")

        if not path:
            # Try to extract file path from the data
            path_match = re.search(
                r"([^\s]+\.txt|[^\s]+\.log|[^\s]+\.json|/[^\s]+)", test_data
            )
            if path_match:
                path = path_match.group(1)
            else:
                path = _safe_home_path("test_file.txt")

        return f"Remove File    {path}"

    def generate_directory_operation_keyword(
        self, description: str, test_data: str
    ) -> str:
        """Generate directory operation keywords."""
        desc_lower = description.lower()

        # Directory creation
        if "create" in desc_lower and (
            "directory" in desc_lower or "dir" in desc_lower
        ):
            path = extract_pattern(test_data, r"(?:dir|directory|path):\s*([^\s,]+)")
            if not path:
                path = _safe_home_path("test_dir")
            return f"Create Directory    {path}"

        # Directory listing
        if "list" in desc_lower and ("directory" in desc_lower or "dir" in desc_lower):
            path = extract_pattern(test_data, r"(?:dir|directory|path):\s*([^\s,]+)")
            if not path:
                path = _SAFE_DEFAULT_ROOT
            return f"List Directory    {path}"

        # Directory removal
        if any(word in desc_lower for word in ["remove", "delete"]) and (
            "directory" in desc_lower or "dir" in desc_lower
        ):
            path = extract_pattern(test_data, r"(?:dir|directory|path):\s*([^\s,]+)")
            if not path:
                path = _safe_home_path("test_dir")
            return f"Remove Directory    {path}"

        # Default
        return f"Run    {test_data}"

    def generate_environment_variable_keyword(
        self, description: str, test_data: str
    ) -> str:
        """Generate environment variable keywords."""
        desc_lower = description.lower()

        # Set environment variable
        if "set" in desc_lower and ("env" in desc_lower or "environment" in desc_lower):
            name = extract_pattern(test_data, r"(?:name|var|variable):\s*([^\s,=]+)")
            value = extract_pattern(test_data, r"(?:value|val):\s*(.+)")

            if not name:
                name = "TEST_VAR"
            if not value:
                value = "test_value"

            return f"Set Environment Variable    {name}    {value}"

        # Get environment variable
        if "get" in desc_lower and ("env" in desc_lower or "environment" in desc_lower):
            name = extract_pattern(test_data, r"(?:name|var|variable):\s*([^\s,=]+)")

            if not name:
                name = "PATH"

            return f"Get Environment Variable    {name}"

        # Default
        return f"Run    {test_data}"

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for an OperatingSystem step."""
        lines = []

        # Add standard step header comments
        lines.extend(self._generate_step_header_comments(step))

        # Extract step information for keyword generation
        description, test_data, _ = extract_step_information(step)

        # Generate Robot keyword based on step content
        combined = f"{description} {test_data}".lower()

        # Determine the type of operation
        refusal = refused_step(description, test_data, negatable=False)
        if refusal:
            keyword = refusal
        elif any(
            file_op in combined
            for file_op in [
                "file",
                "create file",
                "read file",
                "copy file",
                "remove file",
            ]
        ):
            keyword = self.generate_file_operation_keyword(description, test_data)
        elif any(
            dir_op in combined
            for dir_op in ["directory", "dir", "create dir", "list dir"]
        ):
            keyword = self.generate_directory_operation_keyword(description, test_data)
        elif any(
            env_op in combined
            for env_op in ["environment", "env var", "set env", "get env"]
        ):
            keyword = self.generate_environment_variable_keyword(description, test_data)
        else:
            # Default to command execution
            keyword = self.generate_command_keyword(test_data)

        lines.append(keyword)
        return lines
