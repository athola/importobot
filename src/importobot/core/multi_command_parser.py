"""Provides multi-command parsing for Robot Framework conversion.

This module facilitates the conversion of single JSON test steps into multiple
Robot Framework commands, enabling more sophisticated test automation scenarios.
"""

import json
import re
import shlex

from importobot.core.keywords.generators.api_keywords import APIKeywordGenerator
from importobot.core.keywords.generators.builtin_keywords import BuiltInKeywordGenerator
from importobot.core.keywords.generators.database_keywords import find_sql
from importobot.core.pattern_matcher import LibraryDetector, RobotFrameworkLibrary

_FORM = re.compile(
    r"\b(?:fill|enter|input|forms?|details|credentials)\b", re.IGNORECASE
)


class MultiCommandParser:
    """Generate multiple Robot Framework commands from a single JSON step.

    This parser converts single JSON test steps into multiple Robot Framework commands,
    thereby enabling more sophisticated test automation scenarios.
    """

    def parse_test_data(self, test_data: str) -> dict[str, str]:
        """Parse a test data string into key-value pairs."""
        if not test_data:
            return {}

        text = test_data.strip()
        if text.startswith("{"):
            try:
                data = json.loads(text)
            except ValueError:
                data = None
            if isinstance(data, dict):
                return {str(key): str(value) for key, value in data.items()}

        # A comma only separates fields when another label follows it
        parts = [text]
        if "," in text or "\n" in text:
            parts = re.split(r"\s*[,\n]\s*(?=[^,:\n]*:(?!//))", text)
        elif text.count(":") > 1:
            parts = re.split(r"\s+(?=[\w.-]+:(?!//))", text)
        pairs = (part.split(":", 1) for part in parts if ":" in part)
        return {key.strip(): value.strip() for key, value in pairs}

    def should_generate_multiple_commands(
        self, description: str, parsed_data: dict[str, str]
    ) -> bool:
        """Determine if multiple commands should be generated from the parsed data."""
        # Check for form filling scenarios
        if _FORM.search(description):
            # Check for multiple input fields with flexible matching
            input_fields = ["email", "password", "username", "name", "phone", "address"]
            field_count = 0

            for field_name in parsed_data:
                field_lower = field_name.lower()
                # Check for flexible matching including variations
                # with underscores, etc.
                if any(inp in field_lower for inp in input_fields) or any(
                    variation in field_lower
                    for variation in [
                        "mail",
                        "pass",
                        "user",
                        "login",
                        "username",
                        "phone",
                        "tel",
                        "addr",
                    ]
                ):
                    field_count += 1

            if field_count >= 2:
                return True

        # Check for database scenarios with multiple operations
        if "query" in description.lower() and "verify" in description.lower():
            return True

        # Check for API scenarios with request and validation
        if self._is_api_operation(description):
            return True

        # Check for file operations with verification
        if "upload" in description.lower() and "verify" in description.lower():
            return True

        # Detect hash comparison style operations
        return self._is_hash_comparison_operation(description, parsed_data)

    def generate_multiple_robot_keywords(
        self, description: str, parsed_data: dict[str, str], expected: str
    ) -> list[str]:
        """Generate multiple Robot Framework keywords from the parsed data."""
        keywords = []

        # Create full context for library detection
        full_context = (
            f"{description} {expected} "
            f"{' '.join(f'{k}:{v}' for k, v in parsed_data.items())}"
        )

        # Detect the type of operations needed
        if self._is_form_filling_operation(description, parsed_data):
            keywords.extend(
                self._generate_form_filling_keywords(parsed_data, full_context)
            )
        elif self._is_database_operation(description):
            keywords.extend(
                self._generate_database_keywords(description, parsed_data, expected)
            )
        elif self._is_api_operation(description):
            keywords.extend(
                self._generate_api_keywords(description, parsed_data, expected)
            )
        elif self._is_file_upload_operation(description):
            keywords.extend(self._generate_file_upload_keywords(parsed_data, expected))
        elif self._is_hash_comparison_operation(description, parsed_data):
            keywords.extend(self._generate_command_comparison_keywords(parsed_data))
        else:
            # Fall back to generic processing
            keywords.extend(self._generate_generic_keywords(parsed_data))

        return keywords

    def _is_form_filling_operation(
        self, description: str, parsed_data: dict[str, str]
    ) -> bool:
        """Check if the operation is a form-filling action."""
        # parsed_data parameter is kept for interface consistency
        # but not used in this implementation
        _ = parsed_data  # Mark as intentionally unused
        return bool(_FORM.search(description))

    def _is_database_operation(self, description: str) -> bool:
        """Check if the operation is a database interaction."""
        return "query" in description.lower() and "verify" in description.lower()

    def _is_api_operation(self, description: str) -> bool:
        """Check if the operation is an API call."""
        return bool(re.search(r"\bapis?\b", description, re.IGNORECASE)) or (
            "request" in description.lower() and "validate" in description.lower()
        )

    def _is_file_upload_operation(self, description: str) -> bool:
        """Check if the operation is a file upload."""
        return "upload" in description.lower() and "verify" in description.lower()

    def _is_hash_comparison_operation(
        self, description: str, parsed_data: dict[str, str]
    ) -> bool:
        """Detect whether the step represents a hash comparison workflow."""
        if not parsed_data:
            return False
        keys = {key.lower() for key in parsed_data}
        if {"command_1", "command_2"}.issubset(keys):
            return True
        if {"source_command", "target_command"}.issubset(keys):
            return True
        description_lower = description.lower() if description else ""
        keywords = ["hash", "checksum", "digest", "compare", "diff"]
        return any(token in description_lower for token in keywords)

    def _generate_command_comparison_keywords(
        self, parsed_data: dict[str, str]
    ) -> list[str]:
        """Generate commands to compare the outputs of two hash commands."""
        source_command = (
            parsed_data.get("command_1")
            or parsed_data.get("source_command")
            or parsed_data.get("source")
        )
        target_command = (
            parsed_data.get("command_2")
            or parsed_data.get("target_command")
            or parsed_data.get("target")
        )

        if not source_command or not target_command:
            return []

        source_tokens = self._split_command(source_command)
        target_tokens = self._split_command(target_command)
        if not source_tokens or not target_tokens:
            return []

        commands: list[str] = []
        commands.append(self._format_run_process_command(source_tokens, "hash_source"))
        commands.append(self._format_run_process_command(target_tokens, "hash_target"))
        commands.append(
            "Should Be Equal As Strings    "
            "${hash_source.stdout}    ${hash_target.stdout}"
        )
        return commands

    def _split_command(self, command: str) -> list[str]:
        """Split a shell command into arguments suitable for Robot Framework."""
        try:
            tokens = shlex.split(command)
        except ValueError:
            tokens = command.split()
        return [token for token in tokens if token]

    def _format_run_process_command(self, tokens: list[str], var_name: str) -> str:
        """Format a `Run Process` command that keeps its result in a variable."""
        # An equals sign would make an argument a setting of Run Process
        arguments = [token.replace("=", "\\=") for token in tokens]
        return "    ".join([f"${{{var_name}}}=", "Run Process", *arguments])

    def _generate_form_filling_keywords(
        self, parsed_data: dict[str, str], full_context: str = ""
    ) -> list[str]:
        """Generate form-filling keywords from the parsed data."""
        # Detect which library should be used based on full context
        libraries = LibraryDetector.detect_libraries_from_text(full_context)

        # Choose library: prefer AppiumLibrary if available, fallback to SeleniumLibrary
        if RobotFrameworkLibrary.APPIUM_LIBRARY in libraries:
            prefix = LibraryDetector.get_keyword_prefix_for_library(
                RobotFrameworkLibrary.APPIUM_LIBRARY
            )
        elif RobotFrameworkLibrary.SELENIUM_LIBRARY in libraries:
            prefix = LibraryDetector.get_keyword_prefix_for_library(
                RobotFrameworkLibrary.SELENIUM_LIBRARY
            )
        else:
            # Default to SeleniumLibrary
            prefix = LibraryDetector.get_keyword_prefix_for_library(
                RobotFrameworkLibrary.SELENIUM_LIBRARY
            )

        keywords = []

        for field, value in parsed_data.items():
            field_lower = field.lower()
            if "password" in field_lower or "pass" in field_lower:
                keyword_name = f"{prefix}.Input Password"
                keywords.append(f"{keyword_name}    id={field}    {value}")
            elif any(
                field_type in field_lower
                for field_type in [
                    "email",
                    "mail",
                    "username",
                    "user",
                    "name",
                    "phone",
                    "tel",
                    "address",
                    "addr",
                ]
            ):
                keyword_name = f"{prefix}.Input Text"
                keywords.append(f"{keyword_name}    id={field}    {value}")
            elif field_lower in ["remember", "active", "agree"]:
                if value.lower() in ["true", "yes", "1"]:
                    keywords.append(f"Select Checkbox    id={field}")
                else:
                    keywords.append(f"Unselect Checkbox    id={field}")
            else:
                # Default to text input
                keywords.append(f"{prefix}.Input Text    id={field}    {value}")

        return keywords

    def _generate_database_keywords(
        self, description: str, parsed_data: dict[str, str], expected: str
    ) -> list[str]:
        """Generate database operation keywords."""
        _ = description  # kept for a consistent interface
        sql = next((sql for sql in map(find_sql, parsed_data.values()) if sql), "")
        if not sql:
            return []
        count = re.search(r"\d+", expected) if "return" in expected.lower() else None
        if count:
            return [f"Check Row Count    {sql}    ==    {count.group()}"]
        return [f"Query    {sql}"]

    def _generate_api_keywords(
        self, description: str, parsed_data: dict[str, str], expected: str
    ) -> list[str]:
        """Generate API operation keywords."""
        data = ", ".join(f"{key}: {value}" for key, value in parsed_data.items())
        if not re.search(r"\b(?:url|endpoint|path):|:\s*(?:[A-Z]+\s+)?/", data, re.I):
            return []
        generator = APIKeywordGenerator()
        request = generator.generate_request_keyword(data, description)
        if request.startswith("Fail"):
            return [request]

        keywords = [f"${{response}}=    {request}"]
        if re.search(r"\b[1-5]\d\d\b", expected):
            keywords.append(generator.generate_response_keyword("", expected))
        content = re.search(r"\bcontains\s+(.+)", expected, re.IGNORECASE)
        if content:
            keywords.append(
                f"Should Contain    ${{response.text}}    {content.group(1)}"
            )
        return keywords

    def _generate_file_upload_keywords(
        self, parsed_data: dict[str, str], expected: str
    ) -> list[str]:
        """Generate file upload keywords."""
        keywords = []

        file_path = parsed_data.get("file", "")
        if file_path:
            keywords.append(
                f"SeleniumLibrary.Choose File    id=fileInput    {file_path}"
            )
            keywords.append("SeleniumLibrary.Click Button    id=uploadBtn")

            # Add verification
            if expected and "successfully" in expected.lower():
                # Use library-aware verification
                generator = BuiltInKeywordGenerator()
                verification = generator._generate_library_aware_page_verification(
                    expected,
                    "",  # Use empty string since full_context not available
                )
                keywords.append(verification)

        return keywords

    def _generate_generic_keywords(self, parsed_data: dict[str, str]) -> list[str]:
        """Generate generic keywords for unrecognized patterns."""
        keywords = []

        for field, value in parsed_data.items():
            # Default behavior - treat as text input
            keywords.append(f"SeleniumLibrary.Input Text    id={field}    {value}")

        return keywords

    def detect_field_types(self, parsed_data: dict[str, str]) -> dict[str, str]:
        """Detect input field types from the parsed data."""
        field_types = {}

        for field in parsed_data:
            field_lower = field.lower()

            if "password" in field_lower or "pass" in field_lower:
                field_types[field] = "password"
            elif "email" in field_lower:
                field_types[field] = "text"
            elif field_lower in ["remember", "active", "agree", "accept"]:
                field_types[field] = "checkbox"
            elif field_lower in ["age", "count", "number"]:
                field_types[field] = "text"
            else:
                field_types[field] = "text"

        return field_types

    def generate_robot_commands(
        self, parsed_data: dict[str, str], field_types: dict[str, str]
    ) -> list[str]:
        """Generate Robot Framework commands from parsed data and field types."""
        commands = []

        for field, value in parsed_data.items():
            field_type = field_types.get(field, "text")

            if field_type == "password":
                commands.append(
                    f"SeleniumLibrary.Input Password    id={field}    {value}"
                )
            elif field_type == "checkbox":
                if value.lower() in ["true", "yes", "1"]:
                    commands.append(f"SeleniumLibrary.Select Checkbox    id={field}")
                else:
                    commands.append(f"SeleniumLibrary.Unselect Checkbox    id={field}")
            else:  # text and other types
                commands.append(f"SeleniumLibrary.Input Text    id={field}    {value}")

        return commands
