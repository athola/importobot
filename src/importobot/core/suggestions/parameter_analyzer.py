"""Parameter analysis and improvement suggestions."""

import re
from typing import Any, cast

from importobot.core.constants import (
    EXPECTED_RESULT_FIELD_NAMES,
    STEP_DESCRIPTION_FIELD_NAMES,
    TEST_DATA_FIELD_NAMES,
)
from importobot.core.field_definitions import PARAMETERS_FIELDS
from importobot.core.parsers import GenericTestFileParser
from importobot.utils.logging import get_logger

logger = get_logger()

# Brackets also hold plain text, so the content has to look like a name
_PARAMETER = re.compile(r"[{<\[]([A-Za-z_]\w+)[}>\]]")


# What the name of a parameter means. "report" is no port and "profile" no file.
_FILE = re.compile(r"(?<!pro)file", re.IGNORECASE)
_URL = re.compile(r"url(?:s|(?![a-z]))", re.IGNORECASE)
_PORT = re.compile(
    r"(?:(?<![A-Za-z])port|(?<=[a-z])Port)(?:s|number)?(?![a-z])|(?<![A-Z])PORT(?![A-Z])"
)


def _nested_definitions(parameters: Any) -> list[Any] | None:
    """Return the list of definitions, which Zephyr keeps inside an object."""
    if isinstance(parameters, dict):
        nested = (parameters.get(key) for key in ("entries", "variables", "params"))
        return next((value for value in nested if isinstance(value, list)), None)
    return parameters if isinstance(parameters, list) else None


class ParameterAnalyzer:
    """Analyzes and suggests improvements for test parameters."""

    def check_parameter_mapping(
        self,
        test_case: dict[str, Any],
        steps: list[dict[str, Any]],
        case_num: int,
        suggestions: list[str],
    ) -> None:
        """Check parameter placeholders and suggest Robot Framework variable mapping."""
        # Extract defined parameters
        defined_parameters = self._extract_defined_parameters(test_case)

        # Collect all text sources that might contain parameters
        text_sources = self._collect_text_sources(test_case, steps)
        detected_params, incomplete_params = self._analyze_parameter_patterns(
            text_sources
        )

        # Additional suggestions for undefined parameters
        undefined_params = self._get_undefined_parameters(
            detected_params, incomplete_params, defined_parameters
        )

        if undefined_params:
            var_list = ", ".join(sorted(undefined_params))
            if len(var_list) > 60:
                suggestions.append(
                    f"Test case {case_num}: Consider adding Robot Framework "
                    f"variable mappings for parameters: {var_list[:60]}..."
                )
            else:
                suggestions.append(
                    f"Test case {case_num}: Consider adding Robot Framework "
                    f"variable mappings for parameters: {var_list}"
                )

            # Suggest specific parameter definitions for undefined parameters
            self._suggest_parameter_definitions(undefined_params, case_num, suggestions)

    def improve_parameters(
        self,
        test_case: dict[str, Any],
        test_index: int,
        changes_made: list[dict[str, Any]],
    ) -> None:
        """Add definitions for the parameters that the steps use."""
        field_names = TEST_DATA_FIELD_NAMES + STEP_DESCRIPTION_FIELD_NAMES
        used = {
            name
            for step in GenericTestFileParser().find_steps(test_case)
            for field_name in field_names
            if isinstance(step.get(field_name), str)
            for name in _PARAMETER.findall(step[field_name])
        }
        parameters = self._parameter_list(test_case)
        defined = {
            param.get("name", "") for param in parameters if isinstance(param, dict)
        }
        new_params = self._create_missing_parameters(used, defined)
        if new_params:
            parameters.extend(new_params)
            field, _ = PARAMETERS_FIELDS.find_first(test_case)
            if not field:
                test_case["parameters"] = parameters
            self._record_parameter_changes(changes_made, test_index, new_params)

    def _parameter_list(self, test_case: dict[str, Any]) -> list[Any]:
        """Return the test case's own list of parameters, or a new one."""
        _, parameters = PARAMETERS_FIELDS.find_first(test_case)
        definitions = _nested_definitions(parameters)
        if definitions is None and isinstance(parameters, dict):
            return cast(list[Any], parameters.setdefault("entries", []))
        return [] if definitions is None else definitions

    def _create_missing_parameters(
        self, all_params: set[str], defined_param_names: set[str]
    ) -> list[dict[str, Any]]:
        """Create parameter definitions for missing parameters."""
        new_params = []
        for param in sorted(all_params):
            if param not in defined_param_names:
                default_value, description = self._suggest_default_value_for_param(
                    param
                )
                new_param = {
                    "name": param,
                    "defaultValue": default_value,
                    "description": description,
                }
                new_params.append(new_param)
        return new_params

    def _record_parameter_changes(
        self,
        changes_made: list[dict[str, Any]],
        test_index: int,
        new_params: list[dict[str, Any]],
    ) -> None:
        """Record parameter addition changes."""
        changes_made.append(
            {
                "type": "parameters_added",
                "location": f"test_case_{test_index}",
                "test_case_index": test_index,
                "field": "parameters",
                "original": None,
                "improved": new_params,
                "reason": f"Added parameter definitions: {len(new_params)} params",
            }
        )

    def _collect_text_sources(
        self, test_case: dict[str, Any], steps: list[dict[str, Any]]
    ) -> list[str]:
        """Collect all text from test case that might contain parameters."""
        text_sources: list[str] = []

        # From test case itself
        text_sources.extend(
            test_case[field]
            for field in ["name", "description", "summary"]
            if isinstance(test_case.get(field), str)
        )

        relevant_fields = (
            TEST_DATA_FIELD_NAMES
            + STEP_DESCRIPTION_FIELD_NAMES
            + EXPECTED_RESULT_FIELD_NAMES
        )
        text_sources.extend(
            step[field_name]
            for step in steps
            if isinstance(step, dict)
            for field_name in relevant_fields
            if isinstance(step.get(field_name), str)
        )

        return text_sources

    def _extract_defined_parameters(self, test_case: dict[str, Any]) -> set[str]:
        """Extract defined parameter names from test case."""
        _, parameters = PARAMETERS_FIELDS.find_first(test_case)
        return {
            param["name"]
            for param in _nested_definitions(parameters) or []
            if isinstance(param, dict) and "name" in param
        }

    def _analyze_parameter_patterns(
        self, all_text_sources: list[str]
    ) -> tuple[set[str], set[str]]:
        """Analyze text for parameter patterns and return detected parameters.

        Scan through all text sources to identify parameter patterns and classify
        them as either detected or incomplete parameters.
        """
        detected_params = set()
        incomplete_params = set()

        param_patterns = [
            (r"\$\{([^}]+)\}", "robot"),  # Robot Framework variables
            (r"\{([^}]+)\}", "simple"),  # Simple braces
            (r"<([^>]+)>", "angle"),  # Angle brackets
            (r"\[([^\]]+)\]", "square"),  # Square brackets
        ]

        for text in all_text_sources:
            if not isinstance(text, str):
                continue

            for pattern, pattern_type in param_patterns:
                matches = re.findall(pattern, text)
                for match in matches:
                    clean_param = match.strip()
                    if clean_param and len(clean_param) > 1:
                        if pattern_type == "robot":
                            detected_params.add(clean_param)
                        elif re.search(r"[^\W\d_]", clean_param):
                            # A name has letters; "[1, 2, 3]" is a value
                            incomplete_params.add(clean_param)

        return detected_params, incomplete_params

    def _get_undefined_parameters(
        self,
        detected_params: set[str],
        incomplete_params: set[str],
        defined_parameters: set[str],
    ) -> set[str]:
        """Get parameters that are used but not defined."""
        all_used_params = detected_params | incomplete_params
        return all_used_params - defined_parameters

    def _suggest_default_value_for_param(self, param: str) -> tuple[str, str]:
        """Suggest appropriate default value and description based on parameter name."""
        name_lower = param.lower()

        if _FILE.search(param):
            # Handle numbered files like test_file_1, test_file_2
            if any(num in param for num in ["1", "2", "3", "4", "5"]):
                number = re.search(r"\d+", param)
                base_name = re.sub(r"[_\s]*\d+[_\s]*", "", param.lower())
                if number and base_name:
                    default_value = f"{base_name}{number.group()}.txt"
                    description = f"Test file {param} for hash verification operations."
                    return default_value, description
            default_value = f"{param.replace('_', '').lower()}.txt"
            description = f"The {param.replace('_', ' ')} parameter."
            return default_value, description

        if "content" in name_lower:
            content_desc = (
                param.replace("_", " ").replace("content", "").strip() or "testing"
            )
            return "Sample content for testing", f"The content for {content_desc}."

        if _URL.search(param):
            return (
                f"${{BASE_URL}}/{param.lower()}",
                f"URL parameter for {param.replace('_', ' ')}.",
            )

        if "host" in name_lower:
            return "localhost", f"Host parameter for {param.replace('_', ' ')}."

        if _PORT.search(param):
            return "8080", f"Port parameter for {param.replace('_', ' ')}."

        # Default case
        return f"value_for_{param.lower()}", f"Parameter for {param.replace('_', ' ')}."

    def _suggest_parameter_definitions(
        self, undefined_params: set[str], case_num: int, suggestions: list[str]
    ) -> None:
        """Suggest specific parameter definitions for undefined parameters."""
        for param in sorted(undefined_params):
            default_value, description = self._suggest_default_value_for_param(param)
            param_def = (
                f'{{ "name": "{param}", "defaultValue": "{default_value}", '
                f'"description": "{description}" }}'
            )
            suggestions.append(
                f"Test case {case_num}: Add parameter definition: {param_def}"
            )
