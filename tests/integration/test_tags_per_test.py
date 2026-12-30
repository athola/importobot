"""Tags select the tests they were given to, and no others."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from robot.api import TestSuite
from robot.run import run  # type: ignore[import-untyped]
from robot.utils import unescape  # type: ignore[import-untyped]

from importobot import JsonToRobotConverter
from importobot.__main__ import main

STEPS = [{"step": "Log message", "testData": "message: hi"}]
CASES = [
    {"name": "a", "tags": ["smoke"], "priority": "High", "steps": STEPS},
    {"name": "b", "tags": ["slow", "robot:skip"], "priority": "Low", "steps": STEPS},
]


def _suite(data: dict[str, Any]) -> TestSuite:
    return TestSuite.from_string(JsonToRobotConverter().convert_json_data(data))


def _tags(data: dict[str, Any]) -> dict[str, list[str]]:
    return {test.name: list(test.tags) for test in _suite(data).tests}


def test_each_test_keeps_its_own_tags() -> None:
    """All tags used to be merged into one line for the whole file."""
    assert _tags({"testCases": CASES}) == {
        "a": ["High", "smoke"],
        "b": ["Low", "robot:skip", "slow"],
    }


@pytest.mark.parametrize(
    ("tag", "names"), [("smoke", ["a"]), ("slow", ["b"]), ("High", ["a"])]
)
def test_filtering_by_tag_selects_only_its_tests(tag: str, names: list[str]) -> None:
    """This is what --include does."""
    suite = _suite({"testCases": CASES})
    suite.filter(included_tags=tag)

    assert [test.name for test in suite.tests] == names


def test_a_skip_tag_does_not_skip_the_other_tests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run the suite written by the command itself."""
    source, target = tmp_path / "in.json", tmp_path / "out.robot"
    source.write_text(json.dumps({"testCases": CASES}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["importobot", str(source), str(target)])
    main()

    report = tmp_path / "output.json"
    run(str(target), output=str(report), log=None, report=None, stdout=None)

    tests = json.loads(report.read_text(encoding="utf-8"))["suite"]["tests"]
    assert {test["name"]: test["status"] for test in tests} == {
        "a": "PASS",
        "b": "SKIP",
    }


def test_tags_of_the_whole_suite_reach_every_test() -> None:
    """Tags beside the list of tests, or on a branch of it, are inherited."""
    data = {
        "name": "Root",
        "labels": ["all"],
        "testCases": [CASES[0]],
        "folders": [{"name": "F", "tags": "branch", "tests": [CASES[1]]}],
    }

    assert _tags(data) == {
        "a": ["all", "High", "smoke"],
        "b": ["all", "branch", "Low", "robot:skip", "slow"],
    }


def test_a_single_test_has_its_tags_once() -> None:
    """There is no suite around it whose tags would count."""
    text = JsonToRobotConverter().convert_json_data(CASES[0])

    assert [line for line in text.splitlines() if "smoke" in line] == [
        "    [Tags]    smoke    High"
    ]
    assert "Force Tags" not in text


def test_tags_with_a_special_meaning_are_literal() -> None:
    """A leading hyphen would remove a tag, and an object has a name."""
    case = {
        "name": "a",
        "tags": ["-x", None, "", "#y", "two  words"],
        "priority": {"name": "High"},
        "steps": STEPS,
    }

    (test,) = _suite(case).tests
    assert [unescape(tag) for tag in test.tags] == ["#y", "-x", "High", "two  words"]
    text = JsonToRobotConverter().convert_json_data(case)
    assert r"    [Tags]    \-x    \#y    two \ words    High" in text


def test_tags_and_failures_import_no_library() -> None:
    """Their words say nothing about the keywords a test uses."""
    case = {
        "name": "a",
        "tags": ["ssh", "database", "browser"],
        "steps": [*STEPS, {"when": "query the sql database"}],
    }

    assert "Library" not in JsonToRobotConverter().convert_json_data(case)
