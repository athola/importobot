"""Web and browser keyword generation for Robot Framework."""

import re
from typing import Any

from importobot import config
from importobot.core.keywords.base_generator import BaseKeywordGenerator
from importobot.core.keywords.generators.step_meaning import (
    Check,
    expected_texts,
    read_check,
    refused_step,
    unconverted_step,
)
from importobot.core.keywords.step_values import (
    PAGE_TEXT_LABELS,
    labelled_value,
    plain_value,
    quoted_value,
    step_value,
)
from importobot.core.keywords_registry import RobotFrameworkKeywordRegistry
from importobot.core.pattern_matcher import LibraryDetector, RobotFrameworkLibrary
from importobot.utils.step_processing import extract_step_information

# Compiled regex patterns for performance optimization
_URL_PATTERN = re.compile(r"https?://[^\s,]+")
_DOMAIN = re.compile(
    r"(?:localhost|(?:[\w-]+\.)+[a-z]{2,}|\d+(?:\.\d+){3})(?::\d+)?(?:[/?#]\S*)?",
    re.IGNORECASE,
)
_CLICK_TARGET = re.compile(
    r"\b(?:click|press|tap)\s+(?:on\s+)?(?:the\s+|an?\s+)?(?P<name>.*?)\s*"
    r"\b(?P<kind>button|link)\b",
    re.IGNORECASE,
)
# Ways to find an element. Others, such as "name", are also names of test data.
_STRATEGIES = ("xpath", "css", "id")


def _find_url(text: str) -> str:
    """Return the address in the text, or an empty string."""
    match = _URL_PATTERN.search(text)
    if match:
        return match.group()
    address = step_value(text, "url", "address", "link", "site", "page")
    if address.startswith("/"):
        return f"{config.TEST_SERVER_URL}{address.split()[0]}"
    if _DOMAIN.fullmatch(address):
        scheme = "http" if address.startswith("localhost") else "https"
        return f"{scheme}://{address}"
    return ""


def _find_locator(text: str) -> str:
    """Return the locator of an element in the text, or an empty string."""
    located = labelled_value(text, "locator", "selector", "element")
    if located:
        return located
    text = text.strip()
    if text.startswith(("//", "(//")):
        return text
    for strategy in _STRATEGIES:
        match = re.search(
            rf"(?:^|[,;]\s*){strategy}\s*([:=])\s*\S", text, re.IGNORECASE
        )
        if match:
            # The path itself can contain labels, as in //a[@id="x"]
            path = text[match.end() - 1 :]
            value = labelled_value(f"path: {path}", "path") or path
            return f"{strategy}{match.group(1)}{value}"
    return ""


class WebKeywordGenerator(BaseKeywordGenerator):
    """Generate web and browser-related Robot Framework keywords."""

    def generate_browser_keyword(self, test_data: str) -> str:
        """Generate browser or mobile app opening keyword with appropriate options."""
        # Detect if this is a mobile app context
        mobile_indicators = [
            "platformname",
            "devicename",
            "apppackage",
            "appactivity",
            "bundleid",
        ]
        is_mobile = any(
            indicator in test_data.lower() for indicator in mobile_indicators
        )

        if is_mobile:
            # Use AppiumLibrary Open Application for mobile apps
            _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
                "app_open"
            )
            return f"{keyword_name}    {test_data}"
        else:
            # Use SeleniumLibrary Open Browser for web
            _, keyword_name = RobotFrameworkKeywordRegistry.get_intent_keyword(
                "web_open"
            )
            url = _find_url(test_data) or "${URL}"
            # Add Chrome options to prevent session conflicts in CI/testing environments
            chrome_options = "; ".join(
                f"add_argument('{option}')" for option in config.CHROME_OPTIONS
            )
            return f"{keyword_name}    {url}    chrome    options={chrome_options}"

    def generate_url_keyword(self, test_data: str) -> str:
        """Generate URL navigation keyword."""
        return f"Go To    {_find_url(test_data) or '${URL}'}"

    def generate_navigation_keyword(self, test_data: str) -> str:
        """Generate URL navigation keyword (alias for generate_url_keyword)."""
        return self.generate_url_keyword(test_data)

    def generate_input_keyword(self, field_type: str, test_data: str) -> str:
        """Generate input keyword with intelligent library selection."""
        # Detect which library should be used
        libraries = LibraryDetector.detect_libraries_from_text(
            f"input {field_type} {test_data}"
        )

        # Choose library: prefer AppiumLibrary if available, fallback to SeleniumLibrary
        if RobotFrameworkLibrary.APPIUM_LIBRARY in libraries:
            prefix = LibraryDetector.get_keyword_prefix_for_library(
                RobotFrameworkLibrary.APPIUM_LIBRARY
            )
        elif RobotFrameworkLibrary.SELENIUM_LIBRARY in libraries:
            # For simple username: format, keep backward compatibility
            if ":" in test_data and field_type in test_data:
                # This looks like test data (e.g., "username: testuser"), use simple
                prefix = ""
            else:
                # More complex case, use conflict detection
                prefix = LibraryDetector.get_keyword_prefix_for_library(
                    RobotFrameworkLibrary.SELENIUM_LIBRARY
                )
        else:
            # Default to no prefix (let Robot Framework resolve)
            prefix = ""

        labels = (field_type, r"e-?mail", r"user ?name", "user", "login", "value")
        value = step_value(test_data, *labels) or f"${{{field_type.upper()}}}"
        keyword_name = f"{prefix}.Input Text" if prefix else "Input Text"
        locator = _find_locator(test_data) or f"id={field_type}"
        return f"{keyword_name}    {locator}    {value}"

    def generate_password_keyword(self, test_data: str) -> str:
        """Generate password input keyword with intelligent library selection."""
        # Detect which library should be used
        libraries = LibraryDetector.detect_libraries_from_text(f"password {test_data}")

        # Choose library: prefer AppiumLibrary if available, fallback to SeleniumLibrary
        if RobotFrameworkLibrary.APPIUM_LIBRARY in libraries:
            prefix = LibraryDetector.get_keyword_prefix_for_library(
                RobotFrameworkLibrary.APPIUM_LIBRARY
            )
        elif RobotFrameworkLibrary.SELENIUM_LIBRARY in libraries:
            # For simple password: format, keep backward compatibility
            if ":" in test_data:
                # This looks like test data (e.g., "password: testpass"), use simple
                prefix = ""
            else:
                # More complex case, use conflict detection
                prefix = LibraryDetector.get_keyword_prefix_for_library(
                    RobotFrameworkLibrary.SELENIUM_LIBRARY
                )
        else:
            # Default to no prefix (let Robot Framework resolve)
            prefix = ""

        value = step_value(test_data, "password", "pass", "value") or "${PASSWORD}"
        keyword_name = f"{prefix}.Input Password" if prefix else "Input Password"
        locator = _find_locator(test_data) or "id=password"
        return f"{keyword_name}    {locator}    {value}"

    def generate_click_keyword(self, description: str, test_data: str = "") -> str:
        """Generate click keyword."""
        locator = _find_locator(test_data)
        if locator:
            return f"Click Element    {locator}"

        # Selenium finds buttons and links by the text a user sees
        target = _CLICK_TARGET.search(description)
        name = (
            quoted_value(description)
            or (target.group("name") if target else "")
            or plain_value(test_data)
        )
        if target:
            kind = target.group("kind").title()
            return f"Click {kind}    {name or '${LOCATOR}'}"
        return "Click Element    ${LOCATOR}"

    def _extract_verification_texts(self, test_data: str, expected: str) -> list[str]:
        """Return the texts a step expects to see.

        The expected result comes first: the data is usually input for the step.
        """
        labelled = labelled_value(test_data, *PAGE_TEXT_LABELS)
        if labelled:
            return [labelled]
        return expected_texts(expected) or [step_value(test_data) or "${EXPECTED_TEXT}"]

    def generate_library_aware_page_verification_keyword(
        self, test_data: str, expected: str, library_context: set[Any]
    ) -> str:
        """Generate page verification keyword with library-aware selection.

        This method correctly chooses between SeleniumLibrary and AppiumLibrary
        based on the detected library context, ensuring the right verification
        keyword is used for web vs mobile testing.

        Args:
            test_data: Test data string containing text to verify
            expected: Expected result as fallback
            library_context: Set of RobotFrameworkLibrary enums detected from test

        Returns:
            Library-prefixed verification keyword appropriate for the context,
            on a line of its own for each text:
            - AppiumLibrary.Page Should Contain Text (for mobile)
            - SeleniumLibrary.Page Should Contain (for web)
            - Default to SeleniumLibrary if no proper match can be determined
        """
        if not labelled_value(test_data, *PAGE_TEXT_LABELS):
            outcome = read_check(expected)
            # Messages say "does not exist" themselves; "is not displayed" is about them
            if outcome.is_negative and outcome.kind in (
                "display",
                "present",
                "contain",
            ):
                # "Does not contain x" names the text; the data is something else
                if outcome.kind == "contain" and plain_value(test_data):
                    test_data = ""
                return self.generate_absence_keyword(
                    outcome, expected, test_data, library_context
                )
        texts = self._extract_verification_texts(test_data, expected)
        container = labelled_value(test_data, "container")
        if container:
            return "\n".join(f"Should Contain    {container}    {t}" for t in texts)

        element = labelled_value(test_data, "element", "locator")
        if element:
            named = labelled_value(test_data, *PAGE_TEXT_LABELS[:-1])
            named_texts = [named] if named else expected_texts(expected)
            if RobotFrameworkLibrary.APPIUM_LIBRARY in library_context:
                library, contains = "AppiumLibrary", "Element Should Contain Text"
            else:
                library, contains = "SeleniumLibrary", "Element Should Contain"
            if named_texts:
                return "\n".join(
                    f"{library}.{contains}    {element}    {t}" for t in named_texts
                )
            return f"{library}.Element Should Be Visible    {element}"

        # Use library context to determine verification method
        if RobotFrameworkLibrary.APPIUM_LIBRARY in library_context:
            keyword = "AppiumLibrary.Page Should Contain Text"
        else:
            # Default to SeleniumLibrary if no proper match can be determined
            keyword = "SeleniumLibrary.Page Should Contain"
        return "\n".join(f"{keyword}    {t}" for t in texts)

    def generate_absence_keyword(
        self, check: Check, statement: str, test_data: str, library_context: set[Any]
    ) -> str:
        """Generate a check that a text or an element is not on the page.

        The text must be given as such. A description of what must be absent is never
        on the page itself, so looking for it would always succeed.

        Args:
            check: What the statement denies
            statement: The sentence that says what must be absent
            test_data: Data of the step
            library_context: Libraries the test needs
        """
        given = plain_value(test_data)
        named = labelled_value(
            test_data, *PAGE_TEXT_LABELS, "error", "warning", "alert"
        )
        text = (
            named
            or quoted_value(statement)
            or quoted_value(test_data)
            or ("" if _URL_PATTERN.fullmatch(given) else given)
        )
        container = labelled_value(test_data, "container")
        if container:
            return (
                f"Should Not Contain    {container}    {text or '${UNEXPECTED_TEXT}'}"
            )

        mobile = RobotFrameworkLibrary.APPIUM_LIBRARY in library_context
        library = "AppiumLibrary" if mobile else "SeleniumLibrary"
        text_suffix = " Text" if mobile else ""
        element = labelled_value(test_data, "element", "locator")
        if element and (named or check.kind == "contain"):
            keyword = f"Element Should Not Contain{text_suffix}    {element}"
        elif element:
            # An element that is only hidden still exists
            hidden = check.kind == "display" and not mobile
            name = (
                "Element Should Not Be Visible"
                if hidden
                else ("Page Should Not Contain Element")
            )
            return f"{library}.{name}    {element}"
        else:
            keyword = f"Page Should Not Contain{text_suffix}"
        return f"{library}.{keyword}    {text or '${UNEXPECTED_TEXT}'}"

    def generate_step_keywords(self, step: dict[str, Any]) -> list[str]:
        """Generate Robot Framework keywords for a web-related step."""
        lines = []

        # Add standard step header comments
        lines.extend(self._generate_step_header_comments(step))

        # Extract step information for keyword generation
        description, test_data, _ = extract_step_information(step)

        # Generate Robot keyword based on step content
        combined = f"{description} {test_data}".lower()

        refusal = refused_step(description, test_data, negatable=False)
        if refusal:
            keyword = refusal
        elif "browser" in combined or "open" in combined:
            keyword = self.generate_browser_keyword(test_data)
        elif "navigate" in combined or "url" in combined:
            keyword = self.generate_url_keyword(test_data)
        elif "username" in combined or "user" in combined:
            keyword = self.generate_input_keyword("username", test_data)
        elif "password" in combined:
            keyword = self.generate_password_keyword(test_data)
        elif "click" in combined or "button" in combined:
            keyword = self.generate_click_keyword(description, test_data)
        else:
            keyword = unconverted_step(description, test_data)

        lines.append(keyword)
        return lines
