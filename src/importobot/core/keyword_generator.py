"""Implementation of keyword generation components."""

import re
from collections.abc import Callable
from typing import Any

from importobot.core.context_analyzer import ContextAnalyzer
from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.api_keywords import APIKeywordGenerator
from importobot.core.keywords.generators.builtin_keywords import BuiltInKeywordGenerator
from importobot.core.keywords.generators.database_keywords import (
    DatabaseKeywordGenerator,
    contains_sql,
)
from importobot.core.keywords.generators.file_keywords import FileKeywordGenerator
from importobot.core.keywords.generators.operating_system_keywords import (
    OperatingSystemKeywordGenerator,
)
from importobot.core.keywords.generators.ssh_keywords import SSHKeywordGenerator
from importobot.core.keywords.generators.web_keywords import WebKeywordGenerator
from importobot.core.keywords.step_values import labelled_value, plain_value
from importobot.core.keywords_registry import IntentRecognitionEngine
from importobot.core.multi_command_parser import MultiCommandParser
from importobot.core.parsers import GenericTestFileParser
from importobot.core.pattern_matcher import (
    IntentType,
    LibraryDetector,
    RobotFrameworkLibrary,
)
from importobot.utils.field_extraction import extract_field
from importobot.utils.pattern_extraction import extract_pattern
from importobot.utils.ssh_patterns import (
    SSH_FILE_PATH_INDICATORS,
    SSH_STRONG_INDICATORS,
)
from importobot.utils.step_processing import (
    extract_step_information,
)
from importobot.utils.validation import (
    mark_imported_text,
    split_keywords,
    to_single_line,
)

_PAGE_CHECKS = frozenset(
    {
        IntentType.VERIFY_CONTENT,
        IntentType.CONTENT_VERIFICATION,
        IntentType.ELEMENT_VERIFICATION,
    }
)
_SSH_INTENTS = frozenset(
    intent for intent in IntentType if intent.name.startswith("SSH_")
)
_FILE_INTENTS = frozenset(
    intent for intent in IntentType if intent.name.startswith("FILE_")
)
# Keywords OperatingSystem has as well, for local files
_LOCAL_AND_REMOTE = re.compile(
    r"^(?=(?:(?:File|Directory) Should (?:Not )?Exist|Get File|List Directory)\b)",
    re.MULTILINE,
)

_VERIFY_FIRST = re.compile(r"\bverify.*\b(?:log|record)\b")
_LOG_AND_VERIFY = re.compile(
    r"\b(?:log|record)\b.*(?:\band\b|\bthen\b|&).*\b(?:verify|check|assert)"
    r"|\bverify.*(?:\band\b|\bthen\b|&).*\b(?:log|record)\b"
)
_CONVERT_AND_VERIFY = re.compile(
    r"\b(?:convert|transform).*(?:\band\b|\bthen\b|&).*\b(?:validate|verify|check)"
    r"|\bvalidate.*(?:\band\b|\bthen\b|&).*\b(?:convert|transform)"
)
_LENGTH = re.compile(r"\b(?:check|verify|get)\b.*\blength\b")
_COUNT = re.compile(r"\bcount\b.*\b(?:items|elements)\b")


def _name_ssh_library(keywords: str) -> str:
    """Name SSHLibrary where the keyword could also mean a local file."""
    return _LOCAL_AND_REMOTE.sub("SSHLibrary.", keywords)


class GenericKeywordGenerator(BaseKeywordGenerator):
    """Generic keyword generator for Robot Framework conversion."""

    def __init__(self) -> None:
        """Initialize the generator with specialized generators."""
        super().__init__()  # Initialize the base class
        self.web_generator = WebKeywordGenerator()
        self.database_generator = DatabaseKeywordGenerator()
        self.api_generator = APIKeywordGenerator()
        self.file_generator = FileKeywordGenerator()
        self.ssh_generator = SSHKeywordGenerator()
        self.operating_system_generator = OperatingSystemKeywordGenerator()
        self.builtin_generator = BuiltInKeywordGenerator()
        self.multi_command_parser = MultiCommandParser()
        self.context_analyzer = ContextAnalyzer()

        # Store library context for verification methods
        self.library_context: set[Any] = set()

    def set_library_context(self, libraries: set[Any]) -> None:
        """Set the library context for library-aware verification methods."""
        self.library_context = libraries

    def _get_library_aware_verification(self, content: str) -> str:
        """Get library-aware verification keyword for ambiguous patterns.

        This method delegates to the web generator's library-aware verification
        to ensure consistent behavior across all verification keyword generation.

        Args:
            content: Placeholder content (e.g., "${container}    ${item}")

        Returns:
            Library-prefixed verification keyword for the current context
        """
        if not self.library_context:
            # Fallback to standard verification if no library context
            return f"Should Contain    {content}"

        # Delegate to web generator for consistent library-aware verification
        # Note: content already includes both test_data and expected
        return self.web_generator.generate_library_aware_page_verification_keyword(
            test_data=content, expected="", library_context=self.library_context
        )

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for a step."""
        lines = []

        description, test_data, expected = extract_step_information(step)

        # Add traceability comments in the correct order
        indent = "    "
        if description:
            lines.append(f"{indent}# Step: {to_single_line(description)}")
        if test_data:
            lines.append(f"{indent}# Test Data: {to_single_line(test_data)}")

        # Add security warnings if sensitive data is detected (before Expected Result)
        if test_data:
            security_warnings = self._generate_security_warnings(test_data)
            lines.extend(security_warnings)

        if expected:
            lines.append(f"{indent}# Expected Result: {to_single_line(expected)}")

        description, test_data, expected = (
            mark_imported_text(text) for text in (description, test_data, expected)
        )

        # Check if test_data contains multiple fields that should generate multiple
        # commands (prioritize MultiCommandParser for structured data)
        parsed_data = self.multi_command_parser.parse_test_data(test_data)
        keyword_lines: list[str] = []
        if len(
            parsed_data
        ) > 1 and self.multi_command_parser.should_generate_multiple_commands(
            description, parsed_data
        ):
            # Generate multiple Robot Framework commands from structured testData
            keyword_lines = self.multi_command_parser.generate_multiple_robot_keywords(
                description, parsed_data, expected
            )
        # The data may lack what those commands need; treat it as any other step then
        if keyword_lines:
            lines.extend(
                f"    {line}"
                for keyword_line in keyword_lines
                for line in split_keywords(keyword_line)
            )
        else:
            # Check for composite credential input intent (when no structured data)
            combined = f"{description} {test_data}".lower()
            intent = IntentRecognitionEngine.recognize_intent(combined)

            if intent == IntentType.CREDENTIAL_INPUT:
                # Generate multiple keywords for credential composite intent
                lines.extend(
                    f"    {line}"
                    for keyword_line in self._generate_credential_input_keywords(
                        test_data
                    )
                    for line in split_keywords(keyword_line)
                )
            else:
                keyword_line = self._determine_robot_keyword(
                    description, test_data, expected
                )
                # Some steps need more than one keyword, one per line
                lines.extend(f"    {line}" for line in split_keywords(keyword_line))

        return lines

    def detect_libraries(
        self, steps: list[dict[str, Any]], json_data: dict[str, Any] | None = None
    ) -> set[Any]:
        """Detect required Robot Framework libraries from step content."""
        return LibraryDetector.detect_libraries_from_steps(steps, json_data)

    def _get_parser(self) -> GenericTestFileParser:
        """Get parser instance."""
        return GenericTestFileParser()

    def _extract_field(self, data: dict[str, Any], field_names: list[str]) -> str:
        """Extract value from first matching field name."""
        return extract_field(data, field_names)

    def _determine_robot_keyword(
        self, description: str, test_data: str, expected: str
    ) -> str:
        """Determine Robot Framework keyword based on step content."""
        combined = f"{description} {test_data}".lower()
        intent = IntentRecognitionEngine.recognize_intent(combined)

        combined_keywords = self._generate_combined_keywords(
            description, test_data, expected
        )
        if combined_keywords:
            return combined_keywords

        # Data with SQL in it is a query, however the step describes the check
        if intent in _PAGE_CHECKS and contains_sql(test_data):
            return self.database_generator.generate_query_keyword(test_data)

        # Delegate to specialized generators (using IntentType enums)
        web = self.web_generator
        database = self.database_generator
        api_generator = self.api_generator
        ssh_generator = self.ssh_generator
        os_generator = self.operating_system_generator
        builtin = self.builtin_generator
        web_gen = self.web_generator
        library_aware = web_gen.generate_library_aware_page_verification_keyword

        intent_handlers: dict[Any, Callable[[], str]] = {
            # Web operations
            IntentType.BROWSER_OPEN: (lambda: web.generate_browser_keyword(test_data)),
            IntentType.BROWSER_NAVIGATE: (
                lambda: web.generate_navigation_keyword(test_data)
            ),
            IntentType.INPUT_USERNAME: (
                lambda: web.generate_input_keyword(
                    (
                        "email"
                        if self._has_email_indicator(description, test_data)
                        else "username"
                    ),
                    test_data,
                )
            ),
            IntentType.INPUT_PASSWORD: (
                lambda: web.generate_password_keyword(test_data)
            ),
            IntentType.CLICK_ACTION: (
                lambda: web.generate_click_keyword(description, test_data)
            ),
            IntentType.VERIFY_CONTENT: (
                lambda: (
                    self.web_generator.generate_library_aware_page_verification_keyword(
                        test_data, expected, self.library_context
                    )
                )
            ),
            # Database operations
            IntentType.DATABASE_CONNECT: (
                lambda: database.generate_connect_keyword(test_data)
            ),
            IntentType.DATABASE_EXECUTE: (
                lambda: database.generate_query_keyword(test_data)
            ),
            IntentType.DATABASE_DISCONNECT: lambda: "Disconnect From Database",
            IntentType.DATABASE_MODIFY: (
                lambda: database.generate_modify_keyword(test_data)
            ),
            IntentType.DATABASE_ROW_COUNT: (
                lambda: database.generate_row_count_keyword(test_data, expected)
            ),
            # API operations
            IntentType.API_REQUEST: (
                lambda: api_generator.generate_request_keyword(test_data, description)
            ),
            IntentType.API_SESSION: (
                lambda: api_generator.generate_session_keyword(test_data)
            ),
            IntentType.API_RESPONSE: (
                lambda: api_generator.generate_response_keyword(test_data, expected)
            ),
            # File operations (check for SSH context first)
            IntentType.FILE_EXISTS: lambda: self._handle_file_verification(
                description, test_data
            ),
            IntentType.FILE_REMOVE: lambda: self._handle_file_removal(
                description, test_data
            ),
            IntentType.FILE_VERIFICATION: lambda: self._handle_file_verification(
                description, test_data
            ),
            IntentType.FILE_REMOVAL: lambda: self._handle_file_removal(
                description, test_data
            ),
            IntentType.FILE_TRANSFER: lambda: self._handle_file_transfer(
                description, test_data
            ),
            IntentType.FILE_CREATION: lambda: self._handle_file_creation(
                description, test_data
            ),
            IntentType.FILE_STAT: (
                lambda: os_generator.generate_command_keyword(test_data)
            ),
            # SSH operations
            IntentType.SSH_CONNECT: (
                lambda: ssh_generator.generate_connect_keyword(test_data)
            ),
            IntentType.SSH_LOGIN: lambda: self._handle_ssh_authentication(
                description, test_data
            ),
            IntentType.SSH_CONFIGURATION: lambda: self._handle_ssh_configuration(
                description, test_data
            ),
            IntentType.SSH_DISCONNECT: lambda: self._handle_ssh_disconnect(
                description, test_data
            ),
            IntentType.SSH_EXECUTE: lambda: self._handle_ssh_command_execution(
                description, test_data
            ),
            IntentType.SSH_FILE_UPLOAD: (
                lambda: ssh_generator.generate_file_transfer_keyword(
                    test_data, "upload"
                )
            ),
            IntentType.SSH_FILE_DOWNLOAD: (
                lambda: ssh_generator.generate_file_transfer_keyword(
                    test_data, "download"
                )
            ),
            IntentType.SSH_READ_UNTIL: (
                lambda: ssh_generator.generate_interactive_shell_keyword(
                    test_data, "read_until"
                )
            ),
            IntentType.SSH_WRITE: (
                lambda: ssh_generator.generate_interactive_shell_keyword(
                    test_data, "write"
                )
            ),
            IntentType.SSH_DIRECTORY_CREATE: (
                lambda: ssh_generator.generate_directory_operations_keyword(
                    test_data, "create"
                )
            ),
            IntentType.SSH_DIRECTORY_LIST: (
                lambda: ssh_generator.generate_directory_operations_keyword(
                    test_data, "list"
                )
            ),
            IntentType.SSH_SWITCH_CONNECTION: lambda: (
                "Switch Connection    ${connection_alias}"
            ),
            IntentType.SSH_ENABLE_LOGGING: lambda: (
                self._handle_ssh_enable_logging(test_data)
            ),
            # Command execution
            IntentType.COMMAND_EXECUTION: (
                lambda: os_generator.generate_command_keyword(test_data)
            ),
            # Verification operations
            IntentType.ASSERTION_CONTAINS: (
                lambda: builtin.generate_assert_contains_keyword(test_data, expected)
            ),
            IntentType.ELEMENT_VERIFICATION: (
                lambda: library_aware(test_data, expected, self.library_context)
            ),
            IntentType.CONTENT_VERIFICATION: (
                lambda: library_aware(test_data, expected, self.library_context)
            ),
            # BuiltIn keywords
            IntentType.CONVERT_TO_INTEGER: lambda: (
                self.builtin_generator.generate_convert_to_integer_keyword(test_data)
            ),
            IntentType.CONVERT_TO_STRING: lambda: (
                self.builtin_generator.generate_convert_to_string_keyword(test_data)
            ),
            IntentType.CONVERT_TO_BOOLEAN: lambda: (
                self.builtin_generator.generate_convert_to_boolean_keyword(test_data)
            ),
            IntentType.CONVERT_TO_NUMBER: lambda: (
                self.builtin_generator.generate_convert_to_number_keyword(test_data)
            ),
            IntentType.LOG_MESSAGE: lambda: (
                self.builtin_generator.generate_log_keyword(test_data)
            ),
            IntentType.SET_VARIABLE: lambda: (
                self.builtin_generator.generate_set_variable_keyword(test_data)
            ),
            IntentType.GET_VARIABLE: lambda: (
                self.builtin_generator.generate_get_variable_keyword(test_data)
            ),
            IntentType.CREATE_LIST: lambda: (
                self.builtin_generator.generate_create_list_keyword(test_data)
            ),
            IntentType.CREATE_DICTIONARY: lambda: (
                self.builtin_generator.generate_create_dictionary_keyword(test_data)
            ),
            IntentType.GET_LENGTH: lambda: (
                self.builtin_generator.generate_get_length_keyword(test_data)
            ),
            IntentType.LENGTH_SHOULD_BE: lambda: (
                self.builtin_generator.generate_length_should_be_keyword(
                    test_data, expected
                )
            ),
            IntentType.SHOULD_START_WITH: lambda: (
                self.builtin_generator.generate_should_start_with_keyword(
                    test_data, expected
                )
            ),
            IntentType.SHOULD_END_WITH: lambda: (
                self.builtin_generator.generate_should_end_with_keyword(
                    test_data, expected
                )
            ),
            IntentType.SHOULD_MATCH: lambda: (
                self.builtin_generator.generate_should_match_keyword(
                    test_data, expected
                )
            ),
            IntentType.EVALUATE_EXPRESSION: lambda: (
                self.builtin_generator.generate_evaluate_keyword(test_data)
            ),
            IntentType.RUN_KEYWORD_IF: lambda: (
                self.builtin_generator.generate_run_keyword_if_keyword(test_data)
            ),
            IntentType.REPEAT_KEYWORD: lambda: (
                self.builtin_generator.generate_repeat_keyword_keyword(test_data)
            ),
            IntentType.FAIL_TEST: lambda: (
                self.builtin_generator.generate_fail_keyword(test_data)
            ),
            IntentType.GET_COUNT: lambda: (
                self.builtin_generator.generate_get_count_keyword(test_data, expected)
            ),
        }

        # Execute handler if intent is recognized
        if intent in intent_handlers:
            keywords = intent_handlers[intent]()
            if intent in _SSH_INTENTS or (
                intent in _FILE_INTENTS and self._is_ssh_context(description, test_data)
            ):
                return _name_ssh_library(keywords)
            return keywords

        # Check if this is SSH context but unrecognized operation
        if self._is_ssh_context(description, test_data):
            return "No Operation  # SSH operation not recognized"

        return "No Operation"

    def _is_ssh_context(self, description: str, test_data: str) -> bool:
        """Check if the operation is in SSH context."""
        combined = f"{description} {test_data}".lower()
        # Combine shared SSH patterns with additional local indicators
        additional_indicators = [
            "remote",
            "server",
            "connection",
            "host:",
            "username:",
            "password:",
            "file transfer",
        ]
        ssh_indicators = (
            SSH_STRONG_INDICATORS + additional_indicators + SSH_FILE_PATH_INDICATORS
        )
        return any(indicator in combined for indicator in ssh_indicators)

    def _has_email_indicator(self, description: str, test_data: str) -> bool:
        """Detect if the content refers to an email field specifically."""
        combined = f"{description} {test_data}".lower()
        email_indicators = [
            "email",
            "e-mail",
            "email address",
            "mail address",
        ]
        return any(indicator in combined for indicator in email_indicators)

    def _handle_file_transfer(self, description: str, test_data: str) -> str:
        """Handle file transfer operations, routing to SSH or local file operations."""
        if self._is_ssh_context(description, test_data):
            # Determine if it's upload or download
            if any(word in description.lower() for word in ["upload", "put", "send"]):
                return self.ssh_generator.generate_file_transfer_keyword(
                    test_data, "upload"
                )
            if any(
                word in description.lower()
                for word in ["download", "get", "receive", "retrieve"]
            ):
                return self.ssh_generator.generate_file_transfer_keyword(
                    test_data, "download"
                )
            # Default to upload for SSH file transfers
            return self.ssh_generator.generate_file_transfer_keyword(
                test_data, "upload"
            )
        return self.file_generator.generate_transfer_keyword(test_data, description)

    def _handle_file_verification(self, description: str, test_data: str) -> str:
        """Handle file verification operations."""
        if self._is_ssh_context(description, test_data):
            return self.ssh_generator.generate_file_verification_keyword(test_data)
        # Un-escape double backslashes for proper file path handling
        processed_data = test_data.replace("\\\\", "\\")
        return self.file_generator.generate_exists_keyword(processed_data)

    def _handle_file_removal(self, description: str, test_data: str) -> str:
        """Handle file removal operations."""
        if self._is_ssh_context(description, test_data):
            return self.ssh_generator.generate_file_removal_keyword(test_data)
        return self.file_generator.generate_remove_keyword(test_data)

    def _handle_file_creation(self, description: str, test_data: str) -> str:
        """Handle file creation operations."""
        if self._is_ssh_context(description, test_data):
            return self.ssh_generator.generate_file_creation_keyword(test_data)
        return self.file_generator.generate_create_keyword(description, test_data)

    def _handle_ssh_enable_logging(self, test_data: str) -> str:
        """Handle SSH logging operations."""
        logfile = extract_pattern(test_data, r"(?:logfile|log):\s*([^,\s]+)")
        if logfile:
            return f"Enable Ssh Logging    {logfile}"
        return "Enable Ssh Logging    ${logfile}"

    def _handle_ssh_authentication(self, description: str, test_data: str) -> str:
        """Handle SSH authentication operations."""
        combined = f"{description} {test_data}".lower()

        if "key" in combined or "public" in combined or "private" in combined:
            # SSH key-based authentication
            username = extract_pattern(test_data, r"username:\s*([^,\s]+)")
            keyfile = extract_pattern(test_data, r"(?:keyfile|key):\s*([^,\s]+)")

            if username and keyfile:
                return f"Login With Public Key    {username}    {keyfile}"
            if username:
                return f"Login With Public Key    {username}    ${{keyfile}}"
            return "Login With Public Key    ${username}    ${keyfile}"
        # Regular username/password authentication
        username = extract_pattern(test_data, r"username:\s*([^,\s]+)")
        password = extract_pattern(test_data, r"password:\s*([^,\s]+)")

        if username and password:
            return f"Login    {username}    {password}"
        if username:
            return f"Login    {username}    ${{password}}"
        return "Login    ${username}    ${password}"

    def _handle_ssh_disconnect(self, description: str, test_data: str) -> str:
        """Handle SSH disconnect operations."""
        combined = f"{description} {test_data}".lower()

        if "close all" in combined or ("close" in combined and "all" in combined):
            return "Close All Connections"
        return "Close Connection"

    def _handle_ssh_command_execution(self, description: str, test_data: str) -> str:
        """Handle SSH command execution operations."""
        combined = f"{description} {test_data}".lower()

        if "start" in combined and (
            "command" in combined or "background" in combined or "process" in combined
        ):
            command = extract_pattern(test_data, r"(?:command|cmd):\s*(.+)")
            if command:
                return f"Start Command    {command}"
            return "Start Command    ${command}"
        if "read" in combined and "output" in combined:
            return "Read Command Output"
        return self.ssh_generator.generate_execute_keyword(test_data)

    def analyze_step_context(self, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Analyze context across multiple steps for intelligent suggestions."""
        return self.context_analyzer.analyze_step_context(steps)

    def _handle_ssh_configuration(self, description: str, test_data: str) -> str:
        """Handle SSH configuration operations."""
        combined = f"{description} {test_data}".lower()

        if "client" in combined:
            return self.ssh_generator.generate_configuration_keyword(
                test_data, "client"
            )
        if "default" in combined:
            return self.ssh_generator.generate_configuration_keyword(
                test_data, "default"
            )
        return self.ssh_generator.generate_configuration_keyword(test_data, "client")

    def _generate_credential_input_keywords(self, test_data: str = "") -> list[str]:
        """Generate the keywords that enter a user name and a password.

        Values the step does not give become variables for the author to define.
        """
        username = labelled_value(test_data, r"user ?name", "user", r"e-?mail")
        password = labelled_value(test_data, "password", "pass")
        pair = re.split(r"\s*[/,|]\s*|\s+", plain_value(test_data))
        if len(pair) == 2:
            username, password = pair

        prefix = LibraryDetector.get_keyword_prefix_for_library(
            RobotFrameworkLibrary.SELENIUM_LIBRARY
        )
        prefix = f"{prefix}." if prefix else ""
        return [
            f"{prefix}Input Text    id=username    {username or '${USERNAME}'}",
            f"{prefix}Input Password    id=password    {password or '${PASSWORD}'}",
        ]

    def _generate_combined_keywords(
        self, description: str, test_data: str, expected: str
    ) -> str:
        """Generate keywords for steps that do something and check it.

        Returns an empty string for any other step.
        """
        text = f"{description} {test_data}".lower()
        builtin = self.builtin_generator
        if _LOG_AND_VERIFY.search(text):
            check = self.web_generator.generate_library_aware_page_verification_keyword(
                test_data, expected, self.library_context
            )
            keywords = [builtin.generate_log_keyword(test_data), check]
            if _VERIFY_FIRST.search(text):
                keywords.reverse()
            return "\n".join(keywords)
        if _CONVERT_AND_VERIFY.search(text):
            converted = builtin.generate_convert_to_integer_keyword(test_data)
            return (
                f"${{converted}}=    {converted}\n"
                "Should Be Equal As Strings    ${converted}    "
                f"{expected.strip() or '${EXPECTED}'}"
            )
        if _LENGTH.search(text):
            if re.search(r"\d", expected):
                return builtin.generate_length_should_be_keyword(test_data, expected)
            return builtin.generate_get_length_keyword(test_data)
        if _COUNT.search(text):
            container = (
                labelled_value(test_data, "container", "list", "string")
                or plain_value(test_data)
                or "${CONTAINER}"
            )
            item = labelled_value(test_data, "item", "element") or "${ITEM}"
            number = re.search(r"\d+", expected)
            if number:
                return (
                    f"Should Contain X Times    {container}    {item}    "
                    f"{number.group()}"
                )
            return f"Get Count    {container}    {item}"
        return ""

    def _generate_security_warnings(self, test_data: str) -> list[str]:
        """Generate security warnings for sensitive data in test data."""
        warnings: list[str] = []

        if not test_data:
            return warnings

        test_data = test_data.lower()

        # Check for password usage
        if re.search(r"\bpassword\s*:\s*\S+", test_data, re.IGNORECASE):
            warnings.append("    # WARNING: Hardcoded password detected in test data")

        # Check for other sensitive patterns
        if re.search(
            r"\b(?:api[_\s]*key|secret|token)\s*:\s*\S+", test_data, re.IGNORECASE
        ):
            warnings.append("    # WARNING: Sensitive credential detected in test data")

        # Check for private key files
        if re.search(r"\.pem|\.key|id_rsa|id_dsa", test_data, re.IGNORECASE):
            warnings.append("    # WARNING: Private key file reference detected")

        return warnings
