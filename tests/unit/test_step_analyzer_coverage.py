"""Targeted tests for step analyzer coverage gaps."""

from typing import Any

import pytest

from importobot.core.suggestions.step_analyzer import StepAnalyzer
from importobot.utils.step_processing import collect_command_steps


@pytest.fixture
def analyzer() -> StepAnalyzer:
    """Initialize step analyzer."""
    return StepAnalyzer()


class TestStepImprovement:
    """Test step improvement functionality."""

    def test_improve_steps_basic(self, analyzer: StepAnalyzer) -> None:
        """A step that names its action stays as it is."""
        test_case: dict[str, Any] = {"testScript": {"steps": [{"step": "test action"}]}}
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        assert test_case == {"testScript": {"steps": [{"step": "test action"}]}}
        assert changes_made == []

    def test_improve_steps_missing_action(self, analyzer: StepAnalyzer) -> None:
        """Test step improvement when action is missing."""
        original = {"test_data": "some data", "expected": "some result"}
        improved = {**original, "step": "Execute step action"}
        test_case: dict[str, Any] = {"testScript": {"steps": [dict(original)]}}
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        assert test_case["testScript"]["steps"] == [improved]
        (change,) = changes_made
        assert change["type"] == "step_improved"
        assert change["location"] == "test_case_0_step_1"
        assert change["original"] == original
        assert change["improved"] == improved

    def test_improve_steps_missing_expected(self, analyzer: StepAnalyzer) -> None:
        """Test step improvement when expected result is missing."""
        test_case: dict[str, Any] = {
            "testScript": {
                "steps": [{"step": "perform action", "test_data": "some data"}]
            }
        }
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        # An invented result would become a check in the converted test
        assert test_case["testScript"]["steps"] == [
            {"step": "perform action", "test_data": "some data"}
        ]
        assert changes_made == []

    def test_add_default_action_when_missing(self, analyzer: StepAnalyzer) -> None:
        """Test adding default action when missing."""
        step = {"test_data": "input data", "expected": "expected output"}

        assert analyzer._add_default_action(step) is True
        assert step["step"] == "Enter data"

    def test_improve_single_step_private(self, analyzer: StepAnalyzer) -> None:
        """Test improving single step private method."""
        step = {"step": "test action"}

        assert analyzer._improve_single_step(step) is False
        assert step == {"step": "test action"}

    def test_empty_steps_handling(self, analyzer: StepAnalyzer) -> None:
        """Test handling of empty steps list."""
        test_case: dict[str, Any] = {"testScript": {"steps": []}}
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        # Should add a default step when steps list is empty
        assert len(test_case["testScript"]["steps"]) > 0
        # Should track that a step was added
        assert len(changes_made) > 0
        assert any(change["type"] == "step_added" for change in changes_made)

    def test_none_steps_handling(self, analyzer: StepAnalyzer) -> None:
        """Test handling of None steps."""
        test_case: dict[str, Any] = {}
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        (step,) = test_case["testScript"]["steps"]
        assert step["action"] == "Execute test action"
        assert [change["type"] for change in changes_made] == ["step_added"]

    def test_multiple_steps_processing(self, analyzer: StepAnalyzer) -> None:
        """Test processing multiple steps together."""
        complete: list[dict[str, Any]] = [
            {"step": "first action", "test_data": "data1"},
            {"step": "second action", "expected": "result2"},
        ]
        test_case: dict[str, Any] = {
            "testScript": {"steps": [*map(dict, complete), {"test_data": "data3"}]}
        }
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        assert test_case["testScript"]["steps"] == [
            *complete,
            {"test_data": "data3", "step": "Execute step action"},
        ]
        assert [change["step_index"] for change in changes_made] == [3]


class TestBraceHandling:
    """Test brace matching and fixing functionality."""

    def test_fix_unmatched_braces_in_step(self, analyzer: StepAnalyzer) -> None:
        """Test fixing unmatched braces in step data."""
        test_case: dict[str, Any] = {
            "testScript": {
                "steps": [{"step": "test {unmatched brace", "test_data": "data"}]
            }
        }
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        assert test_case["testScript"]["steps"][0]["step"] == "test {unmatched} brace"
        assert [change["type"] for change in changes_made] == ["step_improved"]

    def test_fix_unmatched_braces_private(self, analyzer: StepAnalyzer) -> None:
        """Test fixing unmatched braces private method."""
        step = {"step": "test {unmatched brace", "test_data": "data"}

        assert analyzer._fix_unmatched_braces(step) is True
        assert step == {"step": "test {unmatched} brace", "test_data": "data"}

    def test_check_brace_matching_private(self, analyzer: StepAnalyzer) -> None:
        """Test brace matching check private method."""
        step = {"step": "test {matched} braces"}
        suggestions: list[str] = []
        # pylint: disable=protected-access
        analyzer._check_brace_matching(step, 1, 1, suggestions)

        # Should not add suggestions for matched braces
        assert len(suggestions) == 0

    def test_fix_brace_mismatches_text(self, analyzer: StepAnalyzer) -> None:
        """Test fixing brace mismatches in text."""
        assert (
            analyzer._fix_brace_mismatches("test {unmatched brace")
            == "test {unmatched} brace"
        )


class TestStepValidation:
    """Test step validation and checking functionality."""

    def test_check_steps_functionality(self, analyzer: StepAnalyzer) -> None:
        """Test check_steps functionality."""
        suggestions: list[str] = []
        analyzer.check_steps(
            [{"step": "test action", "expected": "result"}], 1, suggestions
        )

        assert suggestions == ["Test case 1, Step 1: Add test data field"]

    def test_check_step_ordering(self, analyzer: StepAnalyzer) -> None:
        """Test step ordering check."""
        steps = [
            {"step": "action", "step_number": 2},
            {"step": "action", "step_number": 1},
        ]
        suggestions: list[str] = []
        analyzer.check_step_ordering(steps, 1, suggestions)

        (suggestion,) = suggestions
        assert "Step indices are not in sequential order: [2, 1]" in suggestion

    def test_check_step_fields_private(self, analyzer: StepAnalyzer) -> None:
        """Test checking step fields private method."""
        suggestions: list[str] = []
        analyzer._check_step_fields(
            {"step": "test action", "test_data": "data"}, 1, 1, suggestions
        )

        assert suggestions == ["Test case 1, Step 1: Add expected result field"]

    def test_collect_command_steps(self, analyzer: StepAnalyzer) -> None:
        """Test command step collection."""
        command = {"step": "run command", "test_data": "ls -la"}
        other = {"step": "verify output", "expected": "files listed"}

        assert collect_command_steps([command, other]) == [command]


class TestComplexStepData:
    """Test handling of complex and edge case step data."""

    def test_step_with_special_characters(self, analyzer: StepAnalyzer) -> None:
        """Test step with special characters."""
        step = {
            "step": "test with special chars: !@#$%^&*()",
            "test_data": "data with quotes 'single' and \"double\"",
            "expected": "result with newlines\nand tabs\t",
        }
        test_case: dict[str, Any] = {"testScript": {"steps": [dict(step)]}}
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        assert test_case["testScript"]["steps"] == [step]
        assert changes_made == []

    def test_step_with_nested_data_structures(self, analyzer: StepAnalyzer) -> None:
        """Test step with nested data structures."""

        def nested_step() -> dict[str, Any]:
            return {
                "step": "complex test",
                "test_data": {
                    "nested": {"deep": "value"},
                    "list": [1, 2, 3],
                    "mixed": {"list": ["a", "b"], "value": 42},
                },
                "expected": "complex result",
            }

        test_case: dict[str, Any] = {"testScript": {"steps": [nested_step()]}}
        changes_made: list[dict[str, Any]] = []
        analyzer.improve_steps(test_case, 0, changes_made)

        assert test_case["testScript"]["steps"] == [nested_step()]
        assert changes_made == []

    def test_edge_case_step_data(self, analyzer: StepAnalyzer) -> None:
        """Test edge case step data."""
        edge_case_steps = [
            {"step": ""},  # Empty step
            {"step": "   "},  # Whitespace only
            {"step": None},  # None value
            {},  # Empty dict
        ]
        for step_case in edge_case_steps:
            test_case: dict[str, Any] = {"testScript": {"steps": [step_case]}}
            changes_made: list[dict[str, Any]] = []
            analyzer.improve_steps(test_case, 0, changes_made)

            # Should handle edge cases without errors
            assert "testScript" in test_case
            assert "steps" in test_case["testScript"]
            # Steps should remain a valid list
            assert isinstance(test_case["testScript"]["steps"], list)
            assert isinstance(changes_made, list)
