"""A suite made with templates says as much about its tests as one without."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from robot.api import TestSuite

from importobot import JsonToRobotConverter
from importobot.core.templates import configure_template_sources

TEMPLATE = """*** Test Cases ***
Sample
    Switch Connection    Main
    ${out}=    Execute Command    df -h
"""
UNAME = {"step": "Run", "testData": "remote: uname"}


@pytest.fixture(autouse=True)
def template(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Convert with one template."""
    monkeypatch.chdir(tmp_path)
    Path("sample.robot").write_text(TEMPLATE, encoding="utf-8")
    configure_template_sources(["sample.robot"])


def _suite(data: dict[str, Any]) -> Any:
    text = JsonToRobotConverter().convert_json_data(data)
    assert "SSHLibrary" in text, "rendered without the template"
    return TestSuite.from_string(text)


def _calls(test: Any) -> list[tuple[str, ...]]:
    return [(step.name, *step.args) for step in test.body]


def test_name_and_metadata_are_kept() -> None:
    """The key used to replace the name, and the preconditions were lost."""
    case = {
        "key": "PROJ-1",
        "name": "Kernel name",
        "description": "Asks for the kernel",
        "precondition": "host is up",
        "steps": [UNAME],
    }

    (test,) = _suite({"testCases": [case]}).tests

    assert test.name == "Kernel name"
    assert test.doc == (
        "Asks for the kernel | Metadata: key: PROJ-1 | precondition: host is up"
    )


def test_a_case_without_a_name_uses_its_key() -> None:
    """The key is the next best name."""
    case = {"key": "PROJ-1", "steps": [UNAME]}

    assert _suite({"testCases": [case]}).tests[0].name == "PROJ-1"


def test_tags_of_the_suite_and_the_test() -> None:
    """Each test has its own tags besides those of the suite."""
    case = {
        "name": "A",
        "priority": {"name": "High"},
        "labels": ["slow"],
        "category": "disk",
        "steps": [UNAME],
    }
    other = {"name": "B", "tags": "fast", "steps": [UNAME]}

    tests = _suite({"tags": ["nightly"], "testCases": [case, other]}).tests

    assert [sorted(test.tags) for test in tests] == [
        ["High", "disk", "nightly", "slow"],
        ["fast", "nightly"],
    ]


def test_every_list_of_cases_is_read() -> None:
    """A second list of cases used to be dropped."""
    data = {
        "testCases": [{"name": "A", "steps": [UNAME]}],
        "test_cases": [{"name": "B", "steps": [UNAME]}],
    }

    assert [test.name for test in _suite(data).tests] == ["A", "B"]


@pytest.mark.parametrize(
    "script",
    [
        {"testSteps": [UNAME]},
        {"test_script": {"steps": [UNAME]}},
        {"actions": [UNAME]},
    ],
    ids=lambda script: next(iter(script)),
)
def test_steps_are_found_in_every_field(script: dict[str, Any]) -> None:
    """The templates used to be left out for all but two of the fields."""
    (test,) = _suite({"testCases": [{"name": "A", **script}]}).tests

    assert _calls(test) == [
        ("Switch Connection", "Remote"),
        ("Execute Command", "uname"),
    ]


@pytest.mark.parametrize("index", [None, "a", "2"])
def test_unusable_step_numbers_leave_the_order_alone(index: object) -> None:
    """They used to stop the conversion."""
    steps = [
        {"index": index, "step": "Run", "testData": "remote: uname"},
        {"index": 1, "step": "Run", "testData": "remote: id"},
    ]

    (test,) = _suite({"testCases": [{"name": "A", "steps": steps}]}).tests

    assert _calls(test)[1:] == [("Execute Command", "uname"), ("Execute Command", "id")]


def test_steps_are_sorted_by_their_numbers() -> None:
    """A result can refer to an earlier step, whatever number that one has."""
    steps = [
        {
            "index": 20,
            "step": "Run",
            "testData": "remote: id",
            "expectedResult": "same as step 1",
        },
        {"index": 10, "step": "Run", "testData": "remote: uname"},
    ]

    (test,) = _suite({"testCases": [{"name": "A", "steps": steps}]}).tests

    assert _calls(test)[1:] == [
        ("Execute Command", "uname"),
        ("Execute Command", "id"),
        ("Log", "Expected: same as step 1"),
        ("Should Be Equal As Strings", "${id}", "${uname}"),
    ]


@pytest.mark.parametrize(
    ("expected", "text"),
    [
        ("Output contains Linux", "Linux"),
        ("Should Include MAC address of Eth0.", "MAC address of Eth0"),
        ("it CONTAINS their type", "their type"),
    ],
)
def test_expected_text_is_not_changed(expected: str, text: str) -> None:
    """Checks for the lower-case text failed on correct output."""
    step = {**UNAME, "expectedResult": expected}

    (test,) = _suite({"testCases": [{"name": "A", "steps": [step]}]}).tests

    assert _calls(test)[-1] == ("Should Contain", "${uname}", text)


def test_steps_that_run_nothing_fail() -> None:
    """Logging their text made the test pass without having done them."""
    steps = [
        UNAME,
        {"step": "Unplug  the cable", "expectedResult": "link down"},
        {"expectedResult": "all quiet"},
        {"colour": "red"},
    ]

    text = JsonToRobotConverter().convert_json_data(
        {"testCases": [{"name": "A", "steps": steps}]}
    )
    (test,) = TestSuite.from_string(text).tests

    assert _calls(test)[2:] == [
        ("Fail", "Step not converted: Unplug the cable"),
        ("Fail", "Step not converted: all quiet"),
        ("Fail", 'Step not converted: {"colour": "red"}'),
    ]
    assert "    # Expected: link down" in text.splitlines()


def test_text_on_a_page_is_not_run_as_a_command() -> None:
    """The label was read as the name of a machine, and the text as a command."""
    step = {"step": "Verify the page contains Welcome", "testData": "text: Welcome"}
    case = {"name": "A", "steps": [UNAME, step]}

    text = JsonToRobotConverter().convert_json_data({"testCases": [case]})

    assert "SeleniumLibrary.Page Should Contain    Welcome" in text
    assert "Execute Command    Welcome" not in text


def test_a_test_without_steps_does_not_switch_the_templates_off() -> None:
    """One such test used to undo the templates for the whole file, silently."""
    cases = [{"name": "Draft"}, {"name": "A", "steps": [UNAME]}]

    draft, other = _suite({"testCases": cases}).tests

    assert _calls(draft) == [("Fail", "No test steps found in the source")]
    assert _calls(other) == [
        ("Switch Connection", "Remote"),
        ("Execute Command", "uname"),
    ]
