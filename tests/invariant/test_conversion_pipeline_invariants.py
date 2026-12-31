"""Conversion pipeline invariant tests using Hypothesis.

Tests properties that should hold true for the JSON to Robot Framework conversion:
- Conversion preserves essential test information
- Generated Robot Framework syntax is valid
- Conversion handles edge cases gracefully
- Output is deterministic for same input
"""

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.strategies import DrawFn
from robot.api import get_model
from robot.api.parsing import ModelVisitor, TestCase

from importobot.core.converter import JsonToRobotConverter
from importobot.core.field_definitions import TEST_INDICATORS
from importobot.core.parsers import GenericTestFileParser
from importobot.exceptions import ImportobotError


@st.composite
def _test_case_structure(draw: DrawFn) -> dict[str, str | list[dict[str, str]] | None]:
    """Generate realistic test case structures."""
    return {
        "name": draw(st.text(min_size=1, max_size=100).filter(lambda x: x.strip())),
        "description": draw(st.text(min_size=0, max_size=200)),
        "steps": draw(
            st.lists(
                st.dictionaries(
                    keys=st.sampled_from(
                        ["step", "action", "description", "expected", "expectedResult"]
                    ),
                    values=st.text(min_size=1, max_size=100),
                    min_size=1,
                    max_size=4,
                ),
                min_size=0,
                max_size=10,
            )
        ),
        "status": draw(st.sampled_from(["PASS", "FAIL", "PENDING", "BLOCKED", None])),
        "priority": draw(st.sampled_from(["LOW", "MEDIUM", "HIGH", "CRITICAL", None])),
    }


@st.composite
def json_test_data(draw: DrawFn) -> dict[str, Any]:
    """Generate JSON test data structures."""
    test_cases = draw(st.lists(_test_case_structure(), min_size=1, max_size=5))

    return {
        "testCase": (
            draw(st.sampled_from(test_cases))
            if test_cases
            else draw(_test_case_structure())
        ),
        "project": draw(st.text(min_size=0, max_size=50)),
        "version": draw(st.text(min_size=0, max_size=20)),
        "execution": {
            "status": draw(st.sampled_from(["PASSED", "FAILED", "SKIPPED"])),
            "timestamp": draw(st.text(min_size=0, max_size=30)),
        },
        "metadata": {
            "author": draw(st.text(min_size=0, max_size=50)),
            "tags": draw(
                st.lists(st.text(min_size=1, max_size=20), min_size=0, max_size=5)
            ),
        },
    }


class _Suite(ModelVisitor):  # type: ignore[misc]
    """The tests and syntax errors Robot Framework finds in a suite."""

    def __init__(self, content: str) -> None:
        self.tests: list[TestCase] = []
        self.errors: list[str] = []
        self.visit(get_model(content))

    def visit_TestCase(self, node: TestCase) -> None:
        """Record a test."""
        self.tests.append(node)
        self.generic_visit(node)

    def generic_visit(self, node: Any) -> None:
        """Record the syntax errors of any node."""
        self.errors.extend(getattr(node, "errors", ()))
        super().generic_visit(node)


def _convert(data: Any) -> str:
    """Convert data the way the command line does, from one file to another."""
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in.json"), Path(folder, "out.robot")
        source.write_text(json.dumps(data), encoding="utf-8")
        JsonToRobotConverter().convert_file(str(source), str(target))
        return target.read_text(encoding="utf-8")


def _visible(text: str) -> str:
    """Return the letters and digits, which no escaping or spacing changes."""
    return "".join(char for char in text if char.isalnum())


class TestConversionPipelineInvariants:
    """Conversion pipeline invariant tests."""

    @given(json_test_data())
    @settings(max_examples=30)
    def test_conversion_preserves_test_name_invariant(
        self, test_data: dict[str, Any]
    ) -> None:
        """Invariant: Robot Framework sees one test with the original name."""
        suite = _Suite(_convert(test_data))

        assert len(suite.tests) == 1
        original = _visible(test_data["testCase"]["name"])
        assert not original or _visible(suite.tests[0].name) == original

    @given(json_test_data())
    @settings(max_examples=20)
    def test_conversion_determinism_invariant(self, test_data: dict[str, Any]) -> None:
        """Invariant: Conversion should be deterministic for same input."""
        assert _convert(test_data) == _convert(test_data) == _convert(test_data)

    @given(
        st.dictionaries(
            keys=st.text(min_size=1, max_size=20).filter(
                lambda key: key.lower() not in TEST_INDICATORS
            ),
            values=st.one_of(st.text(), st.integers(), st.lists(st.text())),
            min_size=0,
            max_size=10,
        )
    )
    @settings(max_examples=30)
    def test_malformed_input_handling_invariant(
        self, malformed_data: dict[str, Any]
    ) -> None:
        """Invariant: Data without any test case is refused with a clear error."""
        with pytest.raises(ImportobotError):
            _convert(malformed_data)

    @given(st.text(min_size=0, max_size=1000))
    @settings(max_examples=30)
    def test_unstructured_json_has_no_tests_invariant(self, text: str) -> None:
        """Invariant: The parser finds no tests in arbitrary text."""
        assert GenericTestFileParser().find_tests({"content": text}) == []

    @given(json_test_data())
    @settings(max_examples=20)
    def test_robot_framework_syntax_invariant(self, test_data: dict[str, Any]) -> None:
        """Invariant: Robot Framework parses the suite without errors."""
        suite = _Suite(_convert(test_data))

        assert suite.errors == []
        assert all(test.body for test in suite.tests)

    @given(_test_case_structure())
    @settings(max_examples=20)
    def test_special_characters_handling_invariant(
        self, test_case: dict[str, Any]
    ) -> None:
        """Invariant: Conversion should handle special characters safely."""
        name = test_case["name"] + " äöü@#$%^&*()[]{}|\\:\";'<>?,./`~"
        content = _convert(
            {
                "testCase": {
                    "name": name,
                    "description": "Test with special chars: ñáéíóú ©®™ 中文 ",
                    "steps": [
                        {
                            "action": "Action with \"quotes\" and 'apostrophes'",
                            "expected": "Result with <tags> & ampersands",
                        }
                    ],
                }
            }
        )
        suite = _Suite(content)

        assert suite.errors == []
        assert [_visible(test.name) for test in suite.tests] == [_visible(name)]
        assert "ñáéíóú ©®™ 中文" in content
