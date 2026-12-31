"""Tests for Robot Framework keyword registry and library detection."""

import inspect

import pytest
from SSHLibrary import SSHLibrary  # type: ignore[import-untyped]

from importobot.core.keywords_registry import (
    IntentRecognitionEngine,
    RobotFrameworkKeywordRegistry,
)
from importobot.core.pattern_matcher import IntentType, LibraryDetector, PatternMatcher
from tests.shared_test_data import LIBRARY_DETECTION_TEST_CASES


class TestRobotFrameworkKeywordRegistry:
    """Test RobotFrameworkKeywordRegistry class."""

    def test_keyword_libraries_structure(self) -> None:
        """Test KEYWORD_LIBRARIES has expected structure."""
        libraries = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES

        assert isinstance(libraries, dict)
        assert len(libraries) > 0

        # Check that each library has keywords
        for library_name, keywords in libraries.items():
            assert isinstance(library_name, str)
            assert isinstance(keywords, dict)
            assert len(keywords) > 0

            # Check keyword structure
            for keyword_name, keyword_info in keywords.items():
                assert isinstance(keyword_name, str)
                assert isinstance(keyword_info, dict)
                assert "args" in keyword_info
                assert "description" in keyword_info
                assert isinstance(keyword_info["args"], list)
                assert isinstance(keyword_info["description"], str)

    def test_builtin_library_keywords(self) -> None:
        """Test built-in library keywords are present."""
        builtin = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES.get("builtin", {})

        expected_keywords = ["Log", "Set Variable", "Should Be Equal", "Sleep"]
        for keyword in expected_keywords:
            assert keyword in builtin
            assert "args" in builtin[keyword]
            assert "description" in builtin[keyword]

    def test_selenium_library_keywords(self) -> None:
        """Test SeleniumLibrary keywords are present."""
        selenium = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES.get(
            "SeleniumLibrary", {}
        )

        expected_keywords = ["Open Browser", "Click Element", "Input Text"]
        for keyword in expected_keywords:
            assert keyword in selenium

    def test_ssh_library_keywords_with_security_warnings(self) -> None:
        """Test SSH library keywords include security warnings."""
        ssh = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES.get("SSHLibrary", {})

        # Check that some SSH keywords have security warnings
        open_connection = ssh.get("Open Connection", {})
        assert "security_warning" in open_connection

        execute_command = ssh.get("Execute Command", {})
        assert "security_warning" in execute_command

    def test_intent_to_library_keywords_mapping(self) -> None:
        """Test INTENT_TO_LIBRARY_KEYWORDS mapping."""
        intent_mapping = RobotFrameworkKeywordRegistry.INTENT_TO_LIBRARY_KEYWORDS

        assert isinstance(intent_mapping, dict)
        assert len(intent_mapping) > 0

        # Check some expected mappings
        assert intent_mapping.get("file_create") == ("OperatingSystem", "Create File")
        assert intent_mapping.get("web_open") == ("SeleniumLibrary", "Open Browser")
        assert intent_mapping.get("ssh_connect") == ("SSHLibrary", "Open Connection")

    def test_get_intent_keyword_existing_intent(self) -> None:
        """Test get_intent_keyword for existing intent."""
        library, keyword = RobotFrameworkKeywordRegistry.get_intent_keyword(
            "file_create"
        )

        assert library == "OperatingSystem"
        assert keyword == "Create File"

    def test_get_intent_keyword_nonexistent_intent(self) -> None:
        """Test get_intent_keyword for nonexistent intent."""
        library, keyword = RobotFrameworkKeywordRegistry.get_intent_keyword(
            "nonexistent"
        )

        assert library == "builtin"
        assert keyword == "No Operation"

    def test_intents_reference_known_keywords(self) -> None:
        """Every intent maps to a keyword the registry describes."""
        registry = RobotFrameworkKeywordRegistry
        unknown = {
            intent: (library, keyword)
            for intent, (
                library,
                keyword,
            ) in registry.INTENT_TO_LIBRARY_KEYWORDS.items()
            if keyword not in registry.KEYWORD_LIBRARIES.get(library, {})
        }

        assert unknown == {}

    def test_ssh_keywords_match_installed_library(self) -> None:
        """Registry SSH keywords and arguments must exist in SSHLibrary."""
        ssh = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES["SSHLibrary"]
        problems: list[str] = []

        for keyword, info in ssh.items():
            method = getattr(SSHLibrary, keyword.lower().replace(" ", "_"), None)
            if method is None:
                problems.append(f"{keyword}: not an SSHLibrary keyword")
                continue
            unknown = set(info["args"]) - set(inspect.signature(method).parameters)
            if unknown:
                problems.append(f"{keyword}: unknown arguments {sorted(unknown)}")

        assert problems == []

    @pytest.mark.parametrize(
        "keyword",
        [
            "Close All Connections",
            "Directory Should Exist",
            "File Should Exist",
            "Get Directory",
            "Put Directory",
            "Read Until Prompt",
            "Set Client Configuration",
            "Start Command",
        ],
    )
    def test_registry_covers_ssh_keyword(self, keyword: str) -> None:
        """Common SSHLibrary keywords are described in the registry."""
        info = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES["SSHLibrary"][keyword]

        assert info["description"]


class TestLibraryDetector:
    """Test LibraryDetector class."""

    def test_detect_libraries_from_text_empty_text(self) -> None:
        """Test library detection with empty text."""
        result = LibraryDetector.detect_libraries_from_text("")

        assert result == set()

    def test_detect_libraries_from_text_no_matches(self) -> None:
        """Test library detection with no matching keywords."""
        text = "This is just some plain text with no library keywords"
        result = LibraryDetector.detect_libraries_from_text(text)

        assert result == set()

    def test_detect_libraries_from_text_single_library(self) -> None:
        """Test library detection with single library match."""
        text = "Open browser and navigate to the login page"
        result = LibraryDetector.detect_libraries_from_text(text)

        assert "SeleniumLibrary" in result

    def test_detect_libraries_from_text_multiple_libraries(self) -> None:
        """Test library detection with multiple library matches."""
        text = "Connect to SSH server, run SQL query, and click browser button"
        result = LibraryDetector.detect_libraries_from_text(text)

        assert "SSHLibrary" in result
        assert "DatabaseLibrary" in result
        assert "SeleniumLibrary" in result

    def test_detect_libraries_from_text_case_insensitive(self) -> None:
        """Test library detection is case insensitive."""
        text = "EXECUTE SQL QUERY and BROWSER NAVIGATION"
        result = LibraryDetector.detect_libraries_from_text(text)

        assert "DatabaseLibrary" in result
        assert "SeleniumLibrary" in result

    def test_detect_libraries_from_text_all_library_types(self) -> None:
        """Test detection of all library types."""
        for text, expected_library in LIBRARY_DETECTION_TEST_CASES:
            result = LibraryDetector.detect_libraries_from_text(text)
            assert expected_library in result, (
                f"Failed to detect {expected_library} in '{text}'"
            )

    def test_detect_libraries_from_steps_empty_steps(self) -> None:
        """Test library detection from empty steps."""
        result = LibraryDetector.detect_libraries_from_steps([])

        assert result == set()

    def test_detect_libraries_from_steps_with_content(self) -> None:
        """Test library detection from steps with content."""
        steps = [
            {"action": "open browser", "url": "http://example.com"},
            {"action": "connect to database", "query": "SELECT * FROM users"},
            {"action": "execute command", "cmd": "ls -la"},
        ]

        result = LibraryDetector.detect_libraries_from_steps(steps)

        assert "SeleniumLibrary" in result
        assert "DatabaseLibrary" in result
        assert "Process" in result

    def test_detect_libraries_from_steps_non_string_values(self) -> None:
        """Test library detection handles non-string step values."""
        steps = [{"action": "open browser", "timeout": 30, "enabled": True}]

        result = LibraryDetector.detect_libraries_from_steps(steps)

        assert "SeleniumLibrary" in result


class TestIntentRecognitionEngine:
    """Test IntentRecognitionEngine class."""

    def test_recognize_intent_empty_text(self) -> None:
        """Test intent recognition with empty text."""
        result = IntentRecognitionEngine.recognize_intent("")

        assert result is None

    def test_recognize_intent_no_match(self) -> None:
        """Test intent recognition with no matching patterns."""
        text = "This is just some plain text with no intent patterns"
        result = IntentRecognitionEngine.recognize_intent(text)

        assert result is None

    def test_recognize_intent_file_operations(self) -> None:
        """Test intent recognition for file operations."""
        test_cases = [
            ("verify file exists", IntentType.FILE_EXISTS),
            ("remove the file", IntentType.FILE_REMOVE),
            ("get file from server", IntentType.FILE_TRANSFER),
            ("create a new file", IntentType.FILE_CREATION),
            ("copy file to backup", IntentType.FILE_TRANSFER),
        ]

        for text, expected_intent in test_cases:
            result = IntentRecognitionEngine.recognize_intent(text)
            assert result == expected_intent, (
                f"Failed for '{text}': expected {expected_intent}, got {result}"
            )

    def test_recognize_intent_ssh_operations(self) -> None:
        """Test intent recognition for SSH operations."""
        test_cases = [
            ("open ssh connection", IntentType.SSH_CONNECT),
            ("disconnect from ssh", IntentType.SSH_DISCONNECT),
            ("execute command via ssh", IntentType.SSH_EXECUTE),
        ]

        for text, expected_intent in test_cases:
            result = IntentRecognitionEngine.recognize_intent(text)
            assert result == expected_intent

    def test_recognize_intent_web_operations(self) -> None:
        """Test intent recognition for web operations."""
        test_cases = [
            ("open browser and navigate", IntentType.BROWSER_OPEN),
            ("enter username in field", IntentType.INPUT_USERNAME),
            ("type password", IntentType.INPUT_PASSWORD),
            ("click the button", IntentType.CLICK_ACTION),
        ]

        for text, expected_intent in test_cases:
            result = IntentRecognitionEngine.recognize_intent(text)
            assert result == expected_intent

    def test_recognize_intent_database_operations(self) -> None:
        """Test intent recognition for database operations."""
        test_cases = [
            ("connect to database", IntentType.DATABASE_CONNECT),
            ("execute sql query", IntentType.DATABASE_EXECUTE),
            ("disconnect from db", IntentType.DATABASE_DISCONNECT),
        ]

        for text, expected_intent in test_cases:
            result = IntentRecognitionEngine.recognize_intent(text)
            assert result == expected_intent

    def test_recognize_intent_api_operations(self) -> None:
        """Test intent recognition for API operations."""
        test_cases = [
            ("make get request", IntentType.API_REQUEST),
            ("create api session", IntentType.API_SESSION),
            ("verify response status", IntentType.API_RESPONSE),
        ]

        for text, expected_intent in test_cases:
            result = IntentRecognitionEngine.recognize_intent(text)
            assert result == expected_intent

    def test_recognize_intent_case_insensitive(self) -> None:
        """Test intent recognition is case insensitive."""
        result = IntentRecognitionEngine.recognize_intent("EXECUTE SQL QUERY")

        assert result == IntentType.DATABASE_EXECUTE

    def test_recognize_intent_pattern_priority(self) -> None:
        """Test that more specific patterns are matched first."""
        # "initiate download" should match command_execution before other patterns
        result = IntentRecognitionEngine.recognize_intent(
            "initiate download and verify file"
        )

        assert result == IntentType.COMMAND_EXECUTION

    def test_intent_recognition_uses_pattern_matcher_integration(self) -> None:
        """Test that IntentRecognitionEngine properly integrates with PatternMatcher."""
        # Import PatternMatcher to compare behavior

        pattern_matcher = PatternMatcher()

        # Test cases that should be handled consistently
        test_cases = [
            "connect to ssh server",
            "upload file via ssh",
            "execute database query",
            "open browser window",
            "verify file exists",
        ]

        for test_text in test_cases:
            # Get intent from IntentRecognitionEngine (returns IntentType enum or None)
            intent_engine_result = IntentRecognitionEngine.recognize_intent(test_text)

            # Get intent from PatternMatcher directly (returns IntentType enum or None)
            pattern_matcher_result = pattern_matcher.detect_intent(test_text)

            # They should match since IntentRecognitionEngine uses PatternMatcher
            assert intent_engine_result == pattern_matcher_result, (
                f"Mismatch for '{test_text}': "
                f"IntentRecognitionEngine='{intent_engine_result}' vs "
                f"PatternMatcher='{pattern_matcher_result}'"
            )
