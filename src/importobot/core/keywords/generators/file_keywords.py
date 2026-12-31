"""File operation keyword generation for Robot Framework."""

import json
import re
from typing import Any

from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.step_meaning import (
    denies_existence_of,
    read_check,
    refused_step,
    unconverted_step,
)
from importobot.core.keywords.step_values import find_path, labelled_value
from importobot.utils.pattern_extraction import extract_pattern
from importobot.utils.step_processing import extract_step_information

# A variable that holds the content of a file; ${content_file} holds a path
_CONTENT_VARIABLE = re.compile(
    r"\$\{\w*content(?!_?(?:file|path|name))\w*\}", re.IGNORECASE
)
_SOURCE = r"\b(?:source(?:File)?|from)\s*[:=]\s*([^,\s]+)"
_DESTINATION = r"\b(?:dest|destination(?:File)?|to)\s*[:=]\s*([^,\s]+)"
_RM_COMMAND = re.compile(r"(?:^|(?<=[\s:]))rm\s+(.+)", re.DOTALL)


class FileKeywordGenerator(BaseKeywordGenerator):
    """Generate file operation-related Robot Framework keywords."""

    def generate_transfer_keyword(self, test_data: str, description: str = "") -> str:
        """Generate file transfer keyword."""
        # First try to parse scp command format: scp user@host:/remote/path local_path
        scp_match = re.search(r"scp\s+\w+@[^:]+:([^\s]+)\s+([^\s]+)", test_data)
        if scp_match:
            return "    ".join(["SSHLibrary.Get File", *scp_match.groups()])

        for verb in ("copy", "move"):
            if re.search(rf"\b{verb}", description, re.IGNORECASE):
                return self._extract_copy_move_arguments(
                    f"{verb.title()} File", description, test_data
                )

        source = extract_pattern(test_data, _SOURCE)
        destination = extract_pattern(test_data, _DESTINATION)
        if source and destination:
            return f"Copy File    {source}    {destination}"

        remote = extract_pattern(test_data, r"Remote File Path:\s*([^,\s]+)")
        local = extract_pattern(test_data, r"Local Destination Path:\s*([^,\s]+)")
        if remote or local:
            paths = (remote or "${REMOTE_FILE}", local or "${LOCAL_FILE}")
            return "    ".join(["SSHLibrary.Get File", *paths])
        return f"Get File    {find_path(test_data) or '${FILE_PATH}'}"

    def generate_exists_keyword(self, test_data: str, kind: str = "file") -> str:
        """Generate a check that a file or directory exists."""
        return self._generate_existence_check("Should Exist", test_data, kind)

    def generate_absence_keyword(self, test_data: str, kind: str = "file") -> str:
        """Generate a check that a file or directory does not exist."""
        return self._generate_existence_check("Should Not Exist", test_data, kind)

    def _generate_existence_check(self, check: str, test_data: str, kind: str) -> str:
        """Generate a check of a path for a file or directory."""
        if kind == "directory":
            path = labelled_value(test_data, "directory", "dir", "folder")
            path = path or find_path(test_data) or "${DIRECTORY_PATH}"
            return f"Directory {check}    {path}"
        return f"File {check}    {find_path(test_data) or '${FILE_PATH}'}"

    def generate_remove_keyword(self, test_data: str) -> str:
        """Generate file removal keyword."""
        command = _RM_COMMAND.search(test_data)
        if command and len(command.group(1).split()) > 1:
            return f"Run    {command.group().strip()}"
        path = command.group(1).strip() if command else find_path(test_data)
        return f"Remove File    {path or '${FILE_PATH}'}"

    def generate_create_keyword(self, description: str, test_data: str) -> str:
        """Generate file creation keyword."""
        variables = re.findall(r"\$\{\w+\}", description)
        content = next(filter(_CONTENT_VARIABLE.fullmatch, variables), None)
        path = next((name for name in variables if name != content), None)
        path = path or find_path(test_data) or "${FILE_PATH}"
        content = content or extract_pattern(
            test_data, r"\b(?:file ?content|content|text|data):\s*(.+)"
        )
        return f"Create File    {path}    {content or '${FILE_CONTENT}'}"

    def generate_operation_keyword(self, description: str, test_data: str) -> str:
        """Generate general file operation keyword."""
        desc_lower = description.lower()
        if "read" in desc_lower or "cat" in desc_lower:
            file_var = re.search(r"\$\{(\w+)\}", description)
            if file_var:
                return f"Get File    ${{{file_var.group(1)}}}"
            return f"Get File    {find_path(test_data) or '${FILE_PATH}'}"
        if "copy" in desc_lower:
            return self._extract_copy_move_arguments(
                "Copy File", description, test_data
            )
        if "move" in desc_lower:
            return self._extract_copy_move_arguments(
                "Move File", description, test_data
            )
        return unconverted_step(description, test_data)

    def _extract_copy_move_arguments(
        self, operation: str, description: str, test_data: str
    ) -> str:
        """Extract arguments for copy/move operations."""
        # Extract source and destination from description or test data
        variables = re.findall(r"\$\{([^}]+)\}", description)

        if len(variables) == 2:
            return f"{operation}    ${{{variables[0]}}}    ${{{variables[1]}}}"

        # Try to extract from test data as JSON
        try:
            data = json.loads(test_data)
            source = data.get("sourceFile") or data.get("source")
            dest = data.get("destinationFile") or data.get("destination")
            if source and dest:
                return f"{operation}    {source}    {dest}"
        except (json.JSONDecodeError, AttributeError):
            # Not a JSON string or not a dict, try regex
            pass

        # Try to extract from test data with regex
        source = extract_pattern(test_data, _SOURCE)
        dest = extract_pattern(test_data, _DESTINATION)

        if source and dest:
            return f"{operation}    {source}    {dest}"

        return (
            f"{operation}    {source or '${source_file}'}    "
            f"{dest or '${destination_file}'}"
        )

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for a file operation step."""
        lines = []

        # Add standard step header comments
        lines.extend(self._generate_step_header_comments(step))

        # Extract step information for keyword generation
        description, test_data, _ = extract_step_information(step)

        # Generate Robot keyword based on step content
        combined = f"{description} {test_data}".lower()

        refusal = refused_step(description, test_data, negatable=True)
        absent = denies_existence_of(read_check(description))
        if refusal:
            keyword = refusal
        elif absent:
            keyword = self.generate_absence_keyword(test_data, absent)
        elif "transfer" in combined or "get file" in combined:
            keyword = self.generate_transfer_keyword(test_data)
        elif "exists" in combined or "verify" in combined:
            keyword = self.generate_exists_keyword(test_data)
        elif "remove" in combined or "delete" in combined:
            keyword = self.generate_remove_keyword(test_data)
        elif "create" in combined:
            keyword = self.generate_create_keyword(description, test_data)
        else:
            keyword = self.generate_operation_keyword(description, test_data)

        lines.append(keyword)
        return lines
