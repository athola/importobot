"""The comparison steps and parameters that the suggestion engine adds."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from importobot.core.suggestions import GenericSuggestionEngine
from importobot.core.suggestions.comparison_analyzer import ComparisonAnalyzer
from importobot.core.suggestions.parameter_analyzer import ParameterAnalyzer


def with_commands(*commands: str) -> dict[str, Any]:
    """Return a test case whose steps run the given commands."""
    return {
        "name": "Hashes",
        "steps": [{"step": "Compute the hash", "testData": cmd} for cmd in commands],
    }


def add_comparisons(test_case: dict[str, Any]) -> list[dict[str, Any]]:
    """Add comparison steps to the test case and return those it now holds."""
    changes: list[dict[str, Any]] = []
    steps = test_case["steps"]
    ComparisonAnalyzer().add_comparison_steps(test_case, list(steps), 0, changes)
    return [step for step in steps if "metadata" in step]


def undefined_parameters(test_case: dict[str, Any]) -> list[str]:
    """Return the suggestions about parameters without a definition."""
    suggestions: list[str] = []
    ParameterAnalyzer().check_parameter_mapping(
        test_case, test_case["steps"], 1, suggestions
    )
    return suggestions


class TestComparisonPairs:
    """Only outputs that can be equal are compared."""

    def test_different_commands_are_not_compared(self) -> None:
        """Each command is paired with the same command.

        GIVEN steps that alternate between two hash commands
        WHEN comparison steps are added
        THEN no SHA-256 hash is compared with an MD5 hash
        """
        added = add_comparisons(
            with_commands("sha256sum a", "md5sum a", "sha256sum b", "md5sum b")
        )

        assert [step["testData"] for step in added] == [
            "command_1: sha256sum a, command_2: sha256sum b, "
            "comparison_hint: sha256sum",
            "command_1: md5sum a, command_2: md5sum b, comparison_hint: md5sum",
        ]

    def test_flags_tell_commands_apart(self) -> None:
        """The same program with other flags gives another output.

        GIVEN one hash command that runs with two algorithms
        WHEN comparison steps are added
        THEN there is nothing to compare
        """
        assert not add_comparisons(with_commands("hash --md5 a", "hash --sha1 a"))

    @pytest.mark.parametrize(
        "commands",
        [
            ("sha256sum a", "sha256sum b"),
            ("sha256sum a", "md5sum a", "sha256sum b", "md5sum b"),
            ("sha256sum a", "sha256sum b", "sha256sum c", "sha256sum d"),
        ],
    )
    def test_adding_twice_changes_nothing(self, commands: tuple[str, ...]) -> None:
        """Improving an improved test case keeps it as it is.

        GIVEN a test case that already has its comparison steps
        WHEN comparison steps are added again
        THEN the test case does not change
        """
        test_case = with_commands(*commands)
        add_comparisons(test_case)
        before = copy.deepcopy(test_case)

        add_comparisons(test_case)

        assert test_case == before

    def test_equal_steps_are_told_apart(self) -> None:
        """A command that runs twice is compared after its second run.

        GIVEN two steps with the same text
        WHEN a comparison step is added
        THEN it follows both of them and names both
        """
        test_case = with_commands("sha256sum a", "sha256sum a")

        added = add_comparisons(test_case)

        assert added[0]["metadata"]["sourceSteps"] == [1, 2]
        assert test_case["steps"][2] is added[0]

    def test_numbered_steps_keep_their_numbers(self) -> None:
        """The step numbers of the source tool are used where it gives them.

        GIVEN steps that carry their own index
        WHEN a comparison step is added
        THEN it names those numbers and gets the next one
        """
        test_case = with_commands("sha256sum a", "sha256sum b")
        for index, step in enumerate(test_case["steps"], start=10):
            step["index"] = index

        added = add_comparisons(test_case)

        assert added[0]["metadata"]["sourceSteps"] == [10, 11]
        assert added[0]["index"] == 12

    def test_an_unclosed_quote_does_not_stop_the_analysis(self) -> None:
        """Text that is not a valid shell command is split on spaces.

        GIVEN commands with an apostrophe that nothing closes
        WHEN comparison steps are added
        THEN they are still paired, by the first word
        """
        added = add_comparisons(with_commands("sha256sum it's", "sha256sum b"))

        assert added[0]["description"] == (
            "Verify command outputs are equal for it's and b"
        )


class TestComparisonSuggestions:
    """The text suggestions stop once the comparison exists."""

    @staticmethod
    def suggest(test_case: dict[str, Any]) -> list[str]:
        """Return the comparison suggestions for the test case."""
        suggestions: list[str] = []
        ComparisonAnalyzer().check_result_comparison_opportunities(
            test_case["steps"], 1, suggestions
        )
        return suggestions

    def test_repeated_commands_are_worth_comparing(self) -> None:
        """Repeated commands lead to a suggestion that names their files.

        GIVEN two hash commands on two parameters
        WHEN the test case is checked
        THEN the suggestions name the command and both parameters
        """
        first, second = self.suggest(
            with_commands("sha256sum {left}", "sha256sum {right}")
        )

        assert "repeated 'sha256sum' commands" in first
        assert second.endswith("to compare outputs for: left, right")

    def test_an_added_comparison_is_not_suggested_again(self) -> None:
        """A test case that compares its outputs gets no such suggestion.

        GIVEN a test case that has its comparison step
        WHEN it is checked
        THEN nothing is suggested
        """
        test_case = with_commands("sha256sum {left}", "sha256sum {right}")
        add_comparisons(test_case)

        assert self.suggest(test_case) == []


class TestDefinedParameters:
    """A parameter that the test case defines is not reported as missing."""

    @pytest.mark.parametrize(
        "parameters",
        [
            [{"name": "host"}],
            {"type": "PARAMETER", "entries": [{"name": "host"}]},
            {"variables": [{"name": "host"}]},
            {"params": [{"name": "host"}]},
        ],
    )
    def test_every_shape_of_definition_counts(self, parameters: Any) -> None:
        """Zephyr nests its definitions; they count like a plain list.

        GIVEN a step that uses a parameter which the test case defines
        WHEN the parameters are checked
        THEN nothing is suggested and the test case is not changed
        """
        test_case = {"parameters": parameters, "steps": [{"step": "ping ${host}"}]}
        before = copy.deepcopy(test_case)

        assert undefined_parameters(test_case) == []
        assert test_case == before

    def test_an_empty_definition_is_not_changed_by_a_check(self) -> None:
        """Checking reads the test case and never writes to it.

        GIVEN a parameters object without definitions
        WHEN the parameters are checked
        THEN the missing one is suggested and the object stays as it was
        """
        test_case = {
            "parameters": {"type": "PARAMETER"},
            "steps": [{"step": "ping ${host}"}],
        }

        assert "parameters: host" in undefined_parameters(test_case)[0]
        assert test_case["parameters"] == {"type": "PARAMETER"}

    @pytest.mark.parametrize("parameters", [[], {"entries": []}, {"type": "X"}])
    def test_new_definitions_join_an_empty_list(self, parameters: Any) -> None:
        """An empty list of definitions is filled, not replaced or left empty.

        GIVEN a test case with a place for definitions but none in it
        WHEN the test case is improved
        THEN the definition is in that place
        """
        test_case = {
            "name": "Empty",
            "parameters": parameters,
            "steps": [{"step": "Ping it", "testData": "${host}"}],
        }

        improved, _ = GenericSuggestionEngine().apply_suggestions(test_case)

        filled = improved["parameters"]
        entries = filled["entries"] if isinstance(filled, dict) else filled
        assert [entry["name"] for entry in entries] == ["host"]


class TestDefaultValues:
    """The default value fits what the name of the parameter says."""

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("port", "8080"),
            ("server_port", "8080"),
            ("serverPort", "8080"),
            ("port_number", "8080"),
            ("report_name", "value_for_report_name"),
            ("support_email", "value_for_support_email"),
            ("transport", "value_for_transport"),
            ("url", "${BASE_URL}/url"),
            ("login_url", "${BASE_URL}/login_url"),
            ("baseurl", "${BASE_URL}/baseurl"),
            ("curly_brace", "value_for_curly_brace"),
            ("file_1", "file1.txt"),
            ("file_6", "file6.txt"),
            ("logfile", "logfile.txt"),
            ("profile", "value_for_profile"),
            ("hostname", "localhost"),
            ("page_content", "Sample content for testing"),
            ("user", "value_for_user"),
        ],
    )
    def test_whole_words_choose_the_default(self, name: str, value: str) -> None:
        """A word inside another word does not choose the default value.

        GIVEN a step that uses a parameter without a definition
        WHEN the test case is improved
        THEN the definition gets a value of the kind that the name means
        """
        test_case = {
            "name": "Defaults",
            "steps": [{"step": "Use it", "testData": f"${{{name}}}"}],
        }

        improved, _ = GenericSuggestionEngine().apply_suggestions(test_case)

        assert {p["name"]: p["defaultValue"] for p in improved["parameters"]} == {
            name: value
        }
