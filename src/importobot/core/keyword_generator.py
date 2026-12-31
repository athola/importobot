"""Implementation of keyword generation components."""

import re
from collections.abc import Callable
from typing import Any

from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.api_keywords import APIKeywordGenerator
from importobot.core.keywords.generators.builtin_keywords import BuiltInKeywordGenerator
from importobot.core.keywords.generators.database_keywords import (
    DatabaseKeywordGenerator,
    contains_sql,
    find_sql,
)
from importobot.core.keywords.generators.file_keywords import FileKeywordGenerator
from importobot.core.keywords.generators.operating_system_keywords import (
    OperatingSystemKeywordGenerator,
)
from importobot.core.keywords.generators.ssh_keywords import SSHKeywordGenerator
from importobot.core.keywords.generators.step_meaning import (
    Check,
    Polarity,
    denies_existence_of,
    is_check,
    is_prohibition,
    read_check,
    read_count,
    unconverted_step,
)
from importobot.core.keywords.generators.web_keywords import WebKeywordGenerator
from importobot.core.keywords.step_values import find_path, labelled_value, plain_value
from importobot.core.keywords_registry import IntentRecognitionEngine
from importobot.core.multi_command_parser import MultiCommandParser
from importobot.core.pattern_matcher import (
    IntentType,
    LibraryDetector,
    RobotFrameworkLibrary,
)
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
_PAGE_INTENTS = _PAGE_CHECKS | {
    IntentType.INPUT_USERNAME,
    IntentType.INPUT_PASSWORD,
    IntentType.CREDENTIAL_INPUT,
    IntentType.CLICK_ACTION,
}
# Assertions about a text, and what a negated one of that kind denies
_TEXT_CHECKS = {
    IntentType.ASSERTION_CONTAINS: "contain",
    IntentType.SHOULD_START_WITH: "start",
    IntentType.SHOULD_END_WITH: "end",
    IntentType.SHOULD_MATCH: "match",
}
_SSH_INTENTS = frozenset(
    intent for intent in IntentType if intent.name.startswith("SSH_")
)
_FILE_INTENTS = frozenset(
    intent for intent in IntentType if intent.name.startswith("FILE_")
)
_GETS_FILE = frozenset({IntentType.FILE_TRANSFER, IntentType.SSH_FILE_DOWNLOAD})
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
_AND_VERIFY = re.compile(r"\b(?:and|then)\b(?=\s+(?:verify|check|ensure|confirm)\b)")
_DELETES_FILE = re.compile(r"\s*(?:delete|remove)\b[^.;]*\bfile\b", re.IGNORECASE)
_STATES_EXISTENCE = re.compile(r"\b(?:exists?|present|there)\b", re.IGNORECASE)
_ON_PAGE = re.compile(
    r"^(?!.*\b(?:log|console|terminal|output|response|file)s?\b)"
    r".*\b(?:page|screen|error|warning|message|button|link|dialog|popup|menu)\b",
    re.IGNORECASE | re.DOTALL,
)
_THE_FILE = re.compile(r"\b(?:it|file)\b", re.IGNORECASE)
_STATES_DISPLAY = re.compile(
    r"\b(?:display(?:s|ed)?|shown?|shows|appears?|visible|message|page)\b",
    re.IGNORECASE,
)
# Words that choose an SSH keyword. They are looked for in the wording of the step
# and in labels, never in values, and only as whole words: "restart" starts nothing.
_STARTS_COMMAND = re.compile(
    r"\bstart(?:s|ing)?\b.*\b(?:command|background|process)\b"
    r"|\b(?:command|background|process)\b.*\bstart(?:s|ing)?\b",
    re.IGNORECASE,
)
_EXECUTES = re.compile(r"\b(?:execute|run)\b", re.IGNORECASE)
_READS_OUTPUT = re.compile(r"\bread\b.*\boutput\b|\boutput\b.*\bread\b", re.IGNORECASE)
_KEY_WORDING = re.compile(r"\bkey(?:s|file|pair)?\b|\bpublic\b", re.IGNORECASE)
_KEY_LABEL = re.compile(r"\bkey ?(?:file)?\s*[:=]", re.IGNORECASE)
_ALL_CONNECTIONS = re.compile(
    r"\bclose all\b|\ball\b[\w\s]*\b(?:connections|sessions)\b", re.IGNORECASE
)
_UPLOADS = re.compile(r"\b(?:upload|put|send)(?:s|t?ing)?\b", re.IGNORECASE)
_DOWNLOADS = re.compile(
    r"\b(?:download|get|receive|retrieve)s?\b"
    r"|\bfrom (?:the |a )?(?:remote|server|ssh)\b",
    re.IGNORECASE,
)
_WITHIN_SERVER = re.compile(
    r"\b(?P<verb>move|copy)\b.*\bon (?:the |a )?(?:remote|server|ssh)\b", re.IGNORECASE
)
_FILE_ATTRIBUTE = re.compile(
    r"\bfile (?:size|permissions?|mode|owner)\b"
    r"|\b(?:size|permissions?|mode|owner) of\b.*\bfile\b",
    re.IGNORECASE,
)
_DIRECTORY_EXISTS = re.compile(
    r"\b(?:directory|folder) (?:(?:should|must) )?(?:exists?|is present)\b",
    re.IGNORECASE,
)
_LOCAL_TARGET = re.compile(r"\blocal destination\b", re.IGNORECASE)
# Nothing to convert: these steps are complete once they are reached
_ONLY_WAITS = re.compile(
    r"(?:no[ -]?op(?:eration)?\b|do\s+nothing|no\s+action(?:\s+(?:is\s+)?\w+)?"
    r"|(?:wait|pause|sleep)(?:\s+(?:for\s+)?(?:about\s+)?\d+\s*\w+)?"
    r"|wait\s+(?:for|while)\s+(?:(?!and\b|then\b)[\w-]+\s+)+"
    r"(?:(?:to\s+)?(?:load|finish|complete)s?|(?:is|are)\s+loading))\W*",
    re.IGNORECASE,
)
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

        # Store library context for verification methods
        self.library_context: set[Any] = set()

    def set_library_context(self, libraries: set[Any]) -> None:
        """Set the library context for library-aware verification methods."""
        self.library_context = libraries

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

        # Parsed first: escaped backslashes would break data in JSON format
        parsed_data = {
            mark_imported_text(key): mark_imported_text(value)
            for key, value in self.multi_command_parser.parse_test_data(
                test_data
            ).items()
        }
        description, test_data, expected = (
            mark_imported_text(text) for text in (description, test_data, expected)
        )

        keywords = self._generate_keywords(
            description, test_data, expected, parsed_data
        )
        # Some steps need more than one keyword, one per line
        lines.extend(f"    {line}" for line in split_keywords(keywords))
        return lines

    def _generate_keywords(
        self,
        description: str,
        test_data: str,
        expected: str,
        parsed_data: dict[str, str],
    ) -> str:
        """Generate the keywords of a step, one per line."""
        # Data with several fields can need a keyword for each
        parser = self.multi_command_parser
        if (
            len(parsed_data) > 1
            and parser.should_generate_multiple_commands(description, parsed_data)
            and not self._generate_guarded_keywords(description, test_data, expected)
        ):
            keywords = parser.generate_multiple_robot_keywords(
                description, parsed_data, expected
            )
            # The data may lack what those need; treat it as any other step then
            if keywords:
                return "\n".join(keywords)
        return self._determine_robot_keyword(description, test_data, expected)

    def _generate_guarded_keywords(
        self, description: str, test_data: str, expected: str
    ) -> str:
        """Generate keywords for steps that say what must not be or be done.

        The other generators choose a keyword by the words a step uses, so they
        would do the opposite. Returns an empty string for any other step.
        """
        sentence = description or test_data
        check = read_check(sentence)
        outcome = read_check(expected)
        if is_prohibition(sentence):
            return unconverted_step(sentence)
        if not is_check(sentence):
            return ""

        if check.polarity is Polarity.UNCLEAR:
            outcome = read_check(_AND_VERIFY.split(sentence)[-1])
            if (
                _DELETES_FILE.match(sentence)
                and outcome.is_negative
                and outcome.kind in ("exist", "present")
                and _THE_FILE.search(outcome.subject)
            ):
                return self._remove_and_check_file(sentence, test_data)
            return unconverted_step(sentence)
        if check.is_negative:
            return self._generate_negated_check(check, sentence, test_data, expected)
        # Without words of its own, the step leaves the check to the expected result
        if denies_existence_of(outcome) and not _STATES_DISPLAY.search(sentence):
            if _STATES_EXISTENCE.search(sentence):
                return unconverted_step(sentence)
            return self._generate_negated_check(outcome, sentence, test_data, expected)
        return ""

    def _remove_and_check_file(self, sentence: str, test_data: str) -> str:
        """Generate keywords that remove a file and check that it is gone."""
        removal = self._handle_file_removal(sentence, test_data)
        # The keywords for a remote file include the check
        if "File Should Not Exist" in removal:
            return removal
        return f"{removal}\n{self.file_generator.generate_absence_keyword(test_data)}"

    def _generate_negated_check(
        self, check: Check, sentence: str, test_data: str, expected: str
    ) -> str:
        """Generate the keyword for a check that something is not so."""
        absent = denies_existence_of(check)
        if absent:
            return self._generate_absence_keyword(absent, sentence, test_data)

        intent = self._recognize_intent(sentence, test_data)
        sql = find_sql(test_data) if contains_sql(test_data) else ""
        if sql and check.kind in ("exist", "present"):
            return f"Check Row Count    {sql}    ==    0"
        if intent in _TEXT_CHECKS and check.kind in _TEXT_CHECKS.values():
            return self.builtin_generator.generate_negated_keyword(
                check.kind, test_data, expected
            )
        names_file = re.search(
            r"\bfile\s*$|\bfile\s+(?:does|do|should)\b", check.subject
        )
        on_page = check.kind in ("exist", "present", "display", "contain")
        page_check = intent in _PAGE_CHECKS or (
            intent is None and _ON_PAGE.search(sentence)
        )
        if sql or names_file or not page_check or not on_page:
            return unconverted_step(sentence)
        return self.web_generator.generate_absence_keyword(
            check, sentence, test_data, self.library_context
        )

    def _generate_absence_keyword(
        self, kind: str, sentence: str, test_data: str
    ) -> str:
        """Generate a check that a file or directory does not exist."""
        data = test_data if find_path(test_data) else sentence
        if self._is_ssh_context(sentence, test_data):
            if kind == "directory":
                keyword = self.ssh_generator.generate_directory_operations_keyword(
                    data, "verify_not_exists"
                )
            else:
                keyword = self.ssh_generator.generate_file_verification_keyword(
                    data, should_exist=False
                )
            return _name_ssh_library(keyword)
        return self.file_generator.generate_absence_keyword(data, kind)

    def _generate_misread_keywords(
        self, intent: IntentType | None, description: str, test_data: str
    ) -> str:
        """Generate keywords for steps that mean something else than their intent."""
        if intent in _GETS_FILE and _FILE_ATTRIBUTE.search(description):
            # Get File would download the file
            return unconverted_step(description)
        if intent not in _PAGE_CHECKS:
            return ""
        # Data with SQL in it is a query, however the step describes the check
        if contains_sql(test_data):
            return self.database_generator.generate_query_keyword(test_data)
        if _DIRECTORY_EXISTS.search(description):
            data = test_data if find_path(test_data) else description
            if find_path(data):
                return self._generate_directory_check(description, data)
        return ""

    def _generate_directory_check(self, description: str, data: str) -> str:
        """Generate a check that a directory exists."""
        if self._is_ssh_context(description, data):
            return _name_ssh_library(
                self.ssh_generator.generate_directory_operations_keyword(
                    data, "verify_exists"
                )
            )
        return self.file_generator.generate_exists_keyword(data, "directory")

    def _recognize_intent(self, description: str, test_data: str) -> IntentType | None:
        """Return what the step wants to do."""
        intent = IntentRecognitionEngine.recognize_intent(
            f"{description} {test_data}".lower()
        )
        remote = intent == IntentType.SSH_EXECUTE and self._is_ssh_context(
            description, ""
        )
        # A user can be called "whoami"; one word is no command in a form or on a page
        word = intent in _PAGE_INTENTS and plain_value(test_data).isalnum()
        is_command = self.operating_system_generator.is_command(test_data)
        if is_command and not remote and not word:
            return IntentType.COMMAND_EXECUTION
        return intent

    def detect_libraries(
        self, steps: list[dict[str, Any]], json_data: dict[str, Any] | None = None
    ) -> set[Any]:
        """Detect required Robot Framework libraries from step content."""
        return LibraryDetector.detect_libraries_from_steps(steps, json_data)

    def _determine_robot_keyword(
        self, description: str, test_data: str, expected: str
    ) -> str:
        """Determine Robot Framework keyword based on step content."""
        guarded = self._generate_guarded_keywords(description, test_data, expected)
        if guarded:
            return guarded
        intent = self._recognize_intent(description, test_data)

        combined_keywords = self._generate_combined_keywords(
            description, test_data, expected
        )
        if combined_keywords:
            return combined_keywords

        misread = self._generate_misread_keywords(intent, description, test_data)
        if misread:
            return misread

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
            IntentType.CREDENTIAL_INPUT: (
                lambda: "\n".join(self._generate_credential_input_keywords(test_data))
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
                lambda: database.generate_row_count_keyword(
                    test_data, expected, description
                )
            ),
            # API operations
            IntentType.API_REQUEST: (
                lambda: api_generator.generate_request_keyword(test_data, description)
            ),
            IntentType.API_SESSION: (
                lambda: api_generator.generate_session_keyword(test_data)
            ),
            IntentType.API_RESPONSE: (
                lambda: api_generator.generate_response_keyword(
                    test_data, expected, description
                )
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
            IntentType.SSH_DISCONNECT: lambda: self._handle_ssh_disconnect(description),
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
            IntentType.SSH_ENABLE_LOGGING: lambda: self._handle_ssh_enable_logging(
                test_data
            ),
            # Command execution
            IntentType.COMMAND_EXECUTION: (
                lambda: (
                    os_generator.generate_command_keyword(test_data)
                    if os_generator.is_command(test_data) or not test_data.strip()
                    else unconverted_step(description, test_data)
                )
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
            IntentType.LOG_MESSAGE: lambda: self.builtin_generator.generate_log_keyword(
                test_data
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
            IntentType.LENGTH_SHOULD_BE: lambda: self._generate_length_check(
                description, test_data, expected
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
            IntentType.FAIL_TEST: lambda: self.builtin_generator.generate_fail_keyword(
                test_data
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

        if _ONLY_WAITS.fullmatch(description.strip()):
            return "No Operation"
        if self._is_ssh_context(description, test_data):
            logging = self.ssh_generator.generate_logging_keyword(
                description, test_data
            )
            if logging:
                return logging
        return unconverted_step(description, test_data, expected)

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
        ssh_indicators = SSH_STRONG_INDICATORS + additional_indicators
        # These folders exist on every machine: they are remote in an SSH test only
        if RobotFrameworkLibrary.SSH_LIBRARY in self.library_context:
            ssh_indicators = ssh_indicators + SSH_FILE_PATH_INDICATORS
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
            within_server = _WITHIN_SERVER.search(description)
            if within_server:
                command = "mv" if within_server["verb"].lower() == "move" else "cp"
                return self.ssh_generator.generate_remote_transfer_keyword(
                    test_data, command
                )
            if _UPLOADS.search(description):
                operation = "upload"
            elif _DOWNLOADS.search(description) or _LOCAL_TARGET.search(test_data):
                operation = "download"
            else:
                operation = "upload"
            return self.ssh_generator.generate_file_transfer_keyword(
                test_data, operation
            )
        return self.file_generator.generate_transfer_keyword(test_data, description)

    def _handle_file_verification(self, description: str, test_data: str) -> str:
        """Handle file verification operations."""
        if self._is_ssh_context(description, test_data):
            return self.ssh_generator.generate_file_verification_keyword(test_data)
        return self.file_generator.generate_exists_keyword(test_data)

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
        if _KEY_WORDING.search(description) or _KEY_LABEL.search(test_data):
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

    def _handle_ssh_disconnect(self, description: str) -> str:
        """Handle SSH disconnect operations."""
        if _ALL_CONNECTIONS.search(description):
            return "Close All Connections"
        return "Close Connection"

    def _handle_ssh_command_execution(self, description: str, test_data: str) -> str:
        """Handle SSH command execution operations."""
        # Start Command does not wait, so only the wording of the step may ask for
        # it: the command itself can hold any of these words.
        command = extract_pattern(test_data, r"(?:command|cmd):\s*(.+)")
        if _STARTS_COMMAND.search(description) and (
            not _EXECUTES.search(description) or "background" in description.lower()
        ):
            return f"Start Command    {command or '${command}'}"
        if not test_data.strip() and _READS_OUTPUT.search(description):
            return "Read Command Output"
        if self.operating_system_generator.is_command(plain_value(test_data)):
            test_data = f"command: {test_data}"
        return self.ssh_generator.generate_execute_keyword(test_data)

    def _handle_ssh_configuration(self, description: str, test_data: str) -> str:
        """Handle SSH configuration operations."""
        words = description.lower()
        only_default = "default" in words and "client" not in words
        return self.ssh_generator.generate_configuration_keyword(
            test_data, "default" if only_default else "client"
        )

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
            if read_count(expected):
                return self._generate_length_check(description, test_data, expected)
            return builtin.generate_get_length_keyword(test_data)
        if _COUNT.search(text):
            container = (
                labelled_value(test_data, "container", "list", "string")
                or plain_value(test_data)
                or "${CONTAINER}"
            )
            item = labelled_value(test_data, "item", "element") or "${ITEM}"
            count = read_count(expected)
            if count and count.operator != "==":
                return unconverted_step(description, test_data)
            if count:
                return (
                    f"Should Contain X Times    {container}    {item}    {count.number}"
                )
            return f"Get Count    {container}    {item}"
        return ""

    def _generate_length_check(
        self, description: str, test_data: str, expected: str
    ) -> str:
        """Generate a check of a length. There is no keyword for limits."""
        count = read_count(expected) or read_count(description)
        if count and count.operator != "==":
            return unconverted_step(description, test_data)
        return self.builtin_generator.generate_length_should_be_keyword(
            test_data, expected
        )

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
