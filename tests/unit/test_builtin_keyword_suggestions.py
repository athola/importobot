"""Test suggestion engine for BuiltIn keyword ambiguity resolution."""

import pytest

from importobot.core.suggestions.suggestion_engine import GenericSuggestionEngine


class TestBuiltInKeywordSuggestions:
    """Test suite for suggestion engine handling of BuiltIn keyword ambiguities."""

    @property
    def suggestion_engine(self) -> GenericSuggestionEngine:
        """Get suggestion engine instance."""
        return GenericSuggestionEngine()

    def test_log_vs_assertion_ambiguity_suggestion(self) -> None:
        """Test suggestions for cases where Log vs assertion keywords are ambiguous."""
        test_data = {
            "name": "Ambiguous Log Test",
            "steps": [
                {
                    "step": "log message and verify it appears",
                    "test_data": "message: Test successful",
                    "expected": "Test successful",
                }
            ],
        }

        suggestions = self.suggestion_engine.get_suggestions(test_data)

        text = "\n".join(suggestions)
        assert "step 1: Ambiguous intention - could map to Log keyword" in text

    @pytest.mark.parametrize(
        ("step", "data", "expected", "advice"),
        [
            (
                "convert value and check result",
                "value: 123, target_type: integer",
                "123",
                "Conversion operation mixed with verification",
            ),
            (
                "check length of list",
                "container: [1, 2, 3]",
                "length should be 3",
                "Length operation could map to 'Get Length'",
            ),
            (
                "get count of items in list",
                "container: [1, 2, 1, 3], item: 1",
                "count should be 2",
                "Length operation could map to 'Get Length'",
            ),
            (
                "check string matches pattern",
                "string: abc, pattern: a.c",
                "should match",
                "String operation could map to multiple keywords",
            ),
            (
                "create variable and verify it",
                "name: test_var, value: test_value",
                "variable should exist",
                "Variable operation mixed with verification",
            ),
            (
                "run keyword if the condition holds",
                "condition: x == 'expected'",
                "keyword should execute",
                "Conditional keyword execution detected",
            ),
        ],
    )
    def test_ambiguous_wording_is_explained(
        self, step: str, data: str, expected: str, advice: str
    ) -> None:
        """The one suggestion for the step names what is ambiguous about it."""
        suggestions = self.suggestion_engine.get_suggestions(
            {
                "name": "Ambiguous",
                "description": "One ambiguous step",
                "steps": [{"step": step, "test_data": data, "expected": expected}],
            }
        )

        (suggestion,) = suggestions
        assert suggestion.startswith(f"Test case 1, step 1: {advice}")

    @pytest.mark.parametrize(
        ("step", "data", "expected"),
        [
            ("fail the test", "message: Test failed", "It fails"),
            ("evaluate expression", "expression: 2 + 3", "5"),
        ],
    )
    def test_clear_wording_needs_no_advice(
        self, step: str, data: str, expected: str
    ) -> None:
        suggestions = self.suggestion_engine.get_suggestions(
            {
                "name": "Clear",
                "description": "One clear step",
                "steps": [{"step": step, "test_data": data, "expected": expected}],
            }
        )

        assert suggestions == ["No improvements needed - test data is well-structured"]

    def test_multiple_ambiguities_in_single_test(self) -> None:
        """Test suggestions when multiple ambiguous patterns exist in one test."""
        test_data = {
            "name": "Multiple Ambiguities Test",
            "steps": [
                {
                    "step": "log message",
                    "test_data": "message: Starting test",
                    "expected": "",
                },
                {
                    "step": "convert and verify value",
                    "test_data": "value: 123, type: integer",
                    "expected": "123",
                },
                {
                    "step": "check length and validate",
                    "test_data": "container: [1, 2, 3]",
                    "expected": "length should be 3",
                },
            ],
        }

        suggestions = self.suggestion_engine.get_suggestions(test_data)

        text = "\n".join(suggestions)
        assert "step 2: Conversion operation mixed with verification" in text
        assert "step 3: Length operation could map to 'Get Length'" in text
        # The test has steps, and a list of numbers is not a parameter
        assert "Add test steps" not in text
        assert "parameter" not in text

    def test_well_structured_test_minimal_suggestions(self) -> None:
        """Test that well-structured tests generate minimal suggestions."""
        test_data = {
            "name": "Well Structured Test",
            "description": "A properly structured test case",
            "parameters": [
                {
                    "name": "test_file",
                    "defaultValue": "/tmp/test.txt",
                    "description": "File to test",
                }
            ],
            "steps": [
                {
                    "step": "verify file exists",
                    "test_data": "${test_file}",
                    "expected": "",
                },
                {
                    "step": "log message",
                    "test_data": "Test completed successfully",
                    "expected": "",
                },
                {
                    "step": "assert result equals expected",
                    "test_data": "result: success",
                    "expected": "success",
                },
            ],
        }

        suggestions = self.suggestion_engine.get_suggestions(test_data)

        # Should have minimal suggestions for well-structured tests
        # The primary goal is that BuiltIn keyword ambiguity suggestions
        # should not be triggered
        suggestion_text = " ".join(suggestions).lower()
        builtin_ambiguity_keywords = [
            "ambiguous intention",
            "string operation could map",
            "conversion operation mixed",
            "length operation could map",
            "conditional keyword execution",
            "variable operation mixed",
        ]

        # Assert that no BuiltIn keyword ambiguity suggestions are present
        for keyword in builtin_ambiguity_keywords:
            assert keyword not in suggestion_text, (
                f"Found unexpected BuiltIn ambiguity: {keyword}"
            )

    @pytest.mark.parametrize(
        ("step", "missing"),
        [
            ({"step": "", "test_data": "", "expected": ""}, []),
            ({"step": None, "test_data": None, "expected": None}, []),
            (
                {"step": "test something"},
                ["Add expected result field", "Add test data field"],
            ),
        ],
    )
    def test_edge_case_suggestions(
        self, step: dict[str, str | None], missing: list[str]
    ) -> None:
        """A field that is there but empty is not reported as missing."""
        suggestions = self.suggestion_engine.get_suggestions(
            {"name": "Edge case", "steps": [step]}
        )

        assert suggestions == [
            "Test case 1: Add test case description",
            *(f"Test case 1, Step 1: {advice}" for advice in missing),
        ]

    def test_suggestion_priority_ordering(self) -> None:
        """Test that suggestions are ordered by priority/importance."""
        test_data = {
            "name": "Priority Test",
            "steps": [
                {
                    "step": "complex operation with multiple issues",
                    "test_data": "",  # Missing test data
                    "expected": "",  # Missing expected result
                }
            ],
        }

        suggestions = self.suggestion_engine.get_suggestions(test_data)

        # Should provide suggestions
        assert isinstance(suggestions, list)

        # Critical issues (missing required fields) should come first
        if len(suggestions) > 1:
            first_suggestion = suggestions[0].lower()
            assert any(
                keyword in first_suggestion
                for keyword in ["missing", "required", "add", "empty"]
            )
