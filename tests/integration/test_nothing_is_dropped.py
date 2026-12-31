"""Suites, steps and pages either reach the generated file or stop the run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from robot.api import TestSuite
from robot.run import run  # type: ignore[import-untyped]

from importobot import JsonToRobotConverter, exceptions
from importobot.core.source_formats import normalize_export

HI = [{"step": "Log message", "testData": "message: hi"}]
NO_STEPS = [("Fail", ("No test steps found in the source",))]


def _convert(data: Any) -> dict[str, list[tuple[str, tuple[str, ...]]]]:
    """Return the keywords of each generated test, as Robot Framework reads them."""
    text = JsonToRobotConverter().convert_json_data(data)
    tests: list[Any] = list(TestSuite.from_string(text).tests)
    return {
        test.name: [(item.name, tuple(item.args)) for item in test.body]
        for test in tests
    }


def _case(name: str) -> dict[str, Any]:
    return {"name": name, "steps": HI}


def _not_converted(text: str) -> tuple[str, tuple[str, ...]]:
    return "Fail", (f"Step not converted: {text}",)


LOGIN, LOGOUT = _case("Login"), _case("Logout")


@pytest.mark.parametrize(
    "suite",
    [
        {"name": "Smoke suite", "cases": [LOGIN, LOGOUT]},
        {"name": "Smoke suite", "testCases": [LOGIN, LOGOUT]},
        {"name": "Root", "testsuites": [{"name": "S", "testcases": [LOGIN, LOGOUT]}]},
        {"name": "Root", "testsuite": {"name": "S", "testcase": [LOGIN, LOGOUT]}},
        {
            "name": "Root",
            "folders": [
                {"name": "A", "cases": [LOGIN]},
                {"name": "B", "folders": [{"name": "C", "tests": [LOGOUT]}]},
            ],
        },
        {"name": "Root", "testCases": [LOGIN], "folders": [{"tests": [LOGOUT]}]},
        {"tests": [{"name": "S", "tests": [LOGIN, LOGOUT]}]},
        {"suites": [{"name": "S", "tests": [LOGIN, LOGOUT]}]},
        {"name": "Root", "chapters": [LOGIN, LOGOUT]},
        {"testCase": [LOGIN, LOGOUT]},
        {"testCase": LOGIN, "suites": [{"tests": [LOGOUT]}]},
    ],
)
def test_every_case_of_a_suite_is_converted(suite: dict[str, Any]) -> None:
    """A suite with a name used to become one empty test that passed."""
    assert _convert(suite) == {
        "Login": [("Log", ("hi",))],
        "Logout": [("Log", ("hi",))],
    }


def test_only_a_page_of_results_loses_its_other_fields() -> None:
    """Tags of a suite count for its tests; the labels of a Jira page do not."""
    names = {"labels": "Labels"}

    assert normalize_export({"issues": [LOGIN], "names": names}) == {
        "testCases": [LOGIN]
    }
    assert normalize_export({"tags": ["x"], "suites": [{"cases": [LOGIN]}]}) == {
        "tags": ["x"],
        "testCases": [LOGIN],
    }


def test_a_test_with_steps_and_nested_tests_keeps_both() -> None:
    """Steps next to a list of tests are a test of their own."""
    assert list(_convert({"name": "Setup", "steps": HI, "tests": [LOGIN]})) == [
        "Setup",
        "Login",
    ]


@pytest.mark.parametrize("field", ["data", "results", "issues", "items", "versions"])
def test_lists_that_hold_no_tests_do_not_split_a_test(field: str) -> None:
    """Links, results and data sets of a test are not tests."""
    rows = [{"key": "A-1", "summary": "A bug"}]

    assert _convert({**LOGIN, field: rows}) == {"Login": [("Log", ("hi",))]}
    assert _convert({"name": "Empty", field: rows}) == {"Empty": NO_STEPS}


def test_a_test_with_steps_may_name_linked_tests() -> None:
    """A list of ids is information about the test, not a broken suite."""
    assert list(_convert({**LOGIN, "tests": ["T-1", "T-2"]})) == ["Login"]


@pytest.mark.parametrize(
    ("suite", "field"),
    [
        ({"name": "S", "testCases": []}, "testCases"),
        ({"name": "S", "testCases": None}, "testCases"),
        ({"name": "S", "cases": ["Login", "Logout"]}, "cases"),
        ({"name": "S", "folders": [{"name": "Empty"}]}, "folders"),
        ({"status": "ok", "results": []}, "results"),
    ],
)
def test_a_suite_without_usable_cases_is_refused(
    suite: dict[str, Any], field: str
) -> None:
    """The message names the field, so the export can be corrected."""
    with pytest.raises(
        exceptions.ConversionError, match=f"No test cases found in '{field}'"
    ):
        _convert(suite)


@pytest.mark.parametrize("field", ["testCases", "results"])
def test_entries_that_are_not_cases_are_refused(field: str) -> None:
    """They used to be skipped without a word."""
    with pytest.raises(exceptions.ConversionError, match=f"Item 2 of '{field}'"):
        _convert({field: [LOGIN, "Logout"]})


def test_a_nested_case_without_steps_is_reported() -> None:
    """It fails in the suite, while the folder around it adds nothing."""
    folders = [{"name": "A", "cases": [{"name": "Draft"}, LOGIN]}, {"name": "Empty"}]

    assert _convert({"name": "Root", "folders": folders}) == {
        "Draft": NO_STEPS,
        "Login": [("Log", ("hi",))],
    }


def test_other_records_on_a_page_are_reported() -> None:
    """A row without a name or steps cannot be converted, but it was exported."""
    assert _convert({"results": [LOGIN, {"id": 5}]}) == {
        "Login": [("Log", ("hi",))],
        "Unnamed Test": NO_STEPS,
    }


def test_tags_of_a_nested_suite_reach_its_cases() -> None:
    """Flattening the tree must not lose what is said about a branch."""
    data = {"name": "R", "folders": [{"name": "A", "tags": ["x"], "tests": [LOGIN]}]}

    assert normalize_export(data)["testCases"] == [{**LOGIN, "tags": ["x"]}]


LINES = ["Log message: one", "Log message: two"]


@pytest.mark.parametrize(
    "fields",
    [
        {"steps": LINES},
        {"steps": "\r\n".join(LINES)},
        {"test_steps": [{"step": line} for line in LINES]},
        {"testSteps": LINES},
        {"testScript": {"type": "PLAIN_TEXT", "text": "<br />".join(LINES)}},
        {"testScript": {"type": "BDD", "text": "\n\n".join(LINES)}},
        {"testScript": "\n".join(LINES)},
        {"steps": {"1": {"step": LINES[0]}, "2": {"step": LINES[1]}}},
        {"steps": [{"step_number": 1, "actions": LINES[0]}, {"actions": LINES[1]}]},
    ],
)
def test_steps_given_as_text_are_steps(fields: dict[str, Any]) -> None:
    """Each line or string becomes one step, with its text as a comment."""
    text = JsonToRobotConverter().convert_json_data({"name": "T", **fields})

    comments = [line.strip() for line in text.splitlines() if "# Step:" in line]
    assert comments == [f"# Step: {line}" for line in LINES]


def test_the_path_of_a_script_is_not_a_step() -> None:
    """ "script" often names the automation file and stays documentation."""
    assert _convert({"name": "T", "script": "tests/login.py"}) == {"T": NO_STEPS}


def test_unreadable_steps_fail_in_their_test() -> None:
    """The other steps still convert, and the text of the lost one is shown."""
    steps = [None, *HI, 5, ["a", "b"], {"when": "I log in"}, {}]

    assert _convert({"name": "T", "steps": steps})["T"] == [
        _not_converted("null"),
        ("Log", ("hi",)),
        _not_converted("5"),
        _not_converted('["a", "b"]'),
        _not_converted('{"when": "I log in"}'),
        _not_converted("{}"),
    ]


@pytest.mark.parametrize("fields", [{}, {"steps": []}, {"steps": None}, {"id": 1}])
def test_a_test_without_steps_fails_when_run(
    fields: dict[str, Any], tmp_path: Path
) -> None:
    """A test that checks nothing must not be reported as passed."""
    path = tmp_path / "suite.robot"
    data = {"testCases": [{"name": "T", **fields}, LOGIN]}
    path.write_text(JsonToRobotConverter().convert_json_data(data), encoding="utf-8")

    assert run(str(path), output=None, log=None, report=None) == 1


def test_an_empty_page_adds_no_test(tmp_path: Path) -> None:
    """The last page of a download is often empty."""
    pages = [
        {"results": [LOGIN], "total": 1, "status": "ok"},
        {"results": [], "total": 1, "status": "ok"},
    ]
    source, suite = tmp_path / "in.json", tmp_path / "out.robot"
    source.write_text(json.dumps(pages), encoding="utf-8")

    JsonToRobotConverter().convert_file(str(source), str(suite))

    assert [test.name for test in TestSuite.from_file_system(suite).tests] == ["Login"]


def test_xray_steps_without_an_action_are_kept() -> None:
    """The data and the expected result still say what to do."""
    steps = [
        {"action": "Open", "data": "", "result": ""},
        {"action": "", "data": "user: bob", "result": "filled"},
    ]
    issue = {"key": "A-1", "fields": {"summary": "L", "custom_1": {"steps": steps}}}

    assert normalize_export({"issues": [issue]}) == {
        "testCases": [
            {
                "name": "L",
                "key": "A-1",
                "steps": [
                    {"step": "Open", "testData": "", "expectedResult": ""},
                    {"step": "", "testData": "user: bob", "expectedResult": "filled"},
                ],
            }
        ]
    }


def test_lists_of_other_jira_fields_are_not_steps() -> None:
    """A list without a single action is only believed when it is called steps."""
    rows = [{"data": "x", "result": "y"}]
    issue = {"key": "A-1", "fields": {"summary": "L", "custom_1": rows}}

    assert normalize_export({"issues": [issue]})["testCases"][0]["steps"] == []
