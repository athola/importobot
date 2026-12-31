"""Analyzer for BuiltIn keyword mapping ambiguities and suggestions."""

import re
from typing import Any

from importobot.core.field_definitions import (
    STEP_ACTION_FIELDS,
    STEP_DATA_FIELDS,
    STEP_EXPECTED_FIELDS,
    get_field_value,
)
from importobot.utils.string_cache import data_to_lower_cached

# Patterns that fit a step more than one way, and what to advise about it
_AMBIGUITIES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        (
            r"log.*(?:verify|check|assert)",
            r"(?:verify|check|assert).*log",
            r"log.*(?:and|then).*(?:verify|check)",
            r"(?:verify|check).*(?:and|then).*log",
        ),
        "Ambiguous intention - could map to Log keyword or assertion keyword. "
        "Consider separating logging from verification into distinct steps. "
        "Use 'Log' for simple message output, "
        "or 'Should Contain/Should Be Equal' for verification operations.",
    ),
    (
        (
            r"convert.*(?:and|then).*(?:verify|check|assert)",
            r"(?:verify|check|assert).*(?:and|then).*convert",
            r"convert.*(?:to|as).*(?:integer|string|boolean|number).*(?:verify|check)",
        ),
        "Conversion operation mixed with verification. Consider separating into: "
        "1) Convert To [Type] keyword for data conversion, "
        "2) Should Be Equal keyword for result verification. "
        "This improves clarity and follows Robot Framework best practices.",
    ),
    (
        (
            r"(?:get|check|verify).*length",
            r"length.*(?:should|must|equals?)",
            r"(?:count|size).*(?:should|must|equals?)",
        ),
        "Length operation could map to 'Get Length' (returns length) "
        "or 'Length Should Be' (validates length). "
        "Use 'Get Length' to retrieve and store length, "
        "use 'Length Should Be' for direct validation.",
    ),
    (
        (
            r"(?:string|text).*(?:match|contains?|starts?|ends?)",
            r"(?:should|must).*(?:match|contain|start|end)",
            r"(?:check|verify).*(?:pattern|regex|regexp)",
        ),
        "String operation could map to multiple keywords: Should Start With, "
        "Should End With, Should Match, Should Contain, Get Substring. "
        "Specify the exact string operation needed (contains, starts with, "
        "ends with, matches pattern, etc.) for precise keyword mapping.",
    ),
    (
        (
            r"(?:if|when|unless).*(?:run|execute).*keyword",
            r"(?:run|execute).*keyword.*(?:if|when|unless)",
            r"conditional.*(?:execution|keyword)",
        ),
        "Conditional keyword execution detected. Structure as: "
        "'Run Keyword If    condition    keyword    args' "
        "or 'Run Keyword Unless    condition    keyword    args'. "
        "Clearly separate condition, target keyword, and arguments.",
    ),
    (
        (
            r"(?:set|create|define).*variable.*(?:and|then).*(?:verify|check)",
            r"(?:verify|check).*variable.*(?:exists?|defined)",
        ),
        "Variable operation mixed with verification. Separate into: "
        "1) Set Variable/Create List/Create Dictionary for creation, "
        "2) Variable Should Exist/Should Be Equal for verification. "
        "Use appropriate scope (Global/Suite/Test/Local) for Set Variable.",
    ),
)


class BuiltInKeywordAnalyzer:
    """Analyzer for Robot Framework BuiltIn keyword mapping ambiguities."""

    def check_builtin_keyword_ambiguities(
        self,
        *,
        steps: list[dict[str, Any]],
        test_case_index: int,
        suggestions: list[str],
    ) -> None:
        """Check for BuiltIn keyword mapping ambiguities in test steps."""
        for step_index, step in enumerate(steps, start=1):
            # Handle different field name formats (camelCase vs snake_case)
            description = data_to_lower_cached(
                get_field_value(step, STEP_ACTION_FIELDS)
            )
            test_data = get_field_value(step, STEP_DATA_FIELDS)
            expected = get_field_value(step, STEP_EXPECTED_FIELDS)
            combined = data_to_lower_cached(f"{description} {test_data} {expected}")

            advice = [
                *self._missing_parameters(description, test_data),
                *(
                    text
                    for patterns, text in _AMBIGUITIES
                    if any(re.search(pattern, combined) for pattern in patterns)
                ),
            ]
            suggestions.extend(
                f"Test case {test_case_index}, step {step_index}: {text}"
                for text in advice
            )

    def _missing_parameters(self, description: str, test_data: str) -> list[str]:
        """Return advice for a BuiltIn keyword that needs specific parameters."""
        # Check for generic test_data_for_* patterns that indicate missing proper data
        if "test_data_for_" in test_data and "#" in test_data:
            operation_type = None
            required_format = None

            if "convert_to_" in description or "convert_to_" in test_data:
                if "integer" in test_data or "number" in test_data:
                    operation_type = "conversion to number"
                    required_format = "value: 123"
                elif "string" in test_data:
                    operation_type = "conversion to string"
                    required_format = "value: hello"
                elif "boolean" in test_data:
                    operation_type = "conversion to boolean"
                    required_format = "value: true"
            elif "run_keyword_if" in test_data or "conditionally" in description:
                operation_type = "conditional keyword execution"
                required_format = (
                    "condition: ${status} == 'pass', keyword: Log, args: Success"
                )
            elif "repeat_keyword" in test_data or "repeat" in description:
                operation_type = "keyword repetition"
                required_format = "times: 3, keyword: Log, args: Test message"

            if operation_type and required_format:
                return [
                    f"BuiltIn keyword for {operation_type} requires "
                    f"structured test data. "
                    f"Replace generic test data with: {required_format}"
                ]
        return []
