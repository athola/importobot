"""Every field of a platform export ends up under the name the converter reads."""

from __future__ import annotations

from typing import Any

import pytest

from importobot.core.source_formats import normalize_export


def _only_case(page: dict[str, Any]) -> dict[str, Any]:
    (case,) = normalize_export(page)["testCases"]
    return dict(case)


def test_jira_fields() -> None:
    """Xray issues keep the fields of a test in an inner object."""
    issue = {
        "key": "A-1",
        "fields": {
            "summary": "Login",
            "description": {"content": [{"text": "First"}, {"text": "Second"}]},
            "labels": ["web"],
            "priority": {"id": "2", "name": "High"},
            "customfield_1": [
                {"fields": {"Action": "Open", "Data": "x", "Expected Result": "y"}}
            ],
        },
    }

    assert _only_case({"issues": [issue]}) == {
        "name": "Login",
        "description": "First\nSecond",
        "key": "A-1",
        "labels": ["web"],
        "priority": "High",
        "steps": [{"step": "Open", "testData": "x", "expectedResult": "y"}],
    }


def test_a_jira_issue_without_a_summary_is_named_after_its_key() -> None:
    """The steps may also stand beside the fields."""
    issue = {"key": "A-1", "fields": {"summary": None}, "steps": [{"action": "Open"}]}

    assert _only_case({"issues": [issue]}) == {
        "name": "A-1",
        "key": "A-1",
        "steps": [{"step": "Open", "testData": "", "expectedResult": ""}],
    }


def test_testrail_separated_steps() -> None:
    """The template with one record per step."""
    case = {
        "title": "Login",
        "custom_preconds": "An account",
        "custom_steps_separated": [
            {"content": "Open", "additional_info": "x", "expected": "y"}
        ],
        "custom_steps": None,
        "custom_expected": None,
    }

    assert _only_case({"cases": [case]}) == {
        "title": "Login",
        "precondition": "An account",
        "steps": [{"step": "Open", "testData": "x", "expectedResult": "y"}],
    }


def test_testrail_text_steps() -> None:
    """The template with one text; its result belongs to the last step."""
    case = {"title": "Login", "custom_steps": "Open\n\n Enter", "custom_expected": "y"}

    assert _only_case({"cases": [case]}) == {
        "title": "Login",
        "steps": [{"step": "Open"}, {"step": "Enter", "expectedResult": "y"}],
    }


@pytest.mark.parametrize("as_xml_object", [True, False])
def test_testlink_steps(as_xml_object: bool) -> None:
    """The names of the step fields differ, and XML exports add a level."""
    steps: Any = [{"step_number": 1, "actions": "Open", "expectedresults": "y"}]
    if as_xml_object:
        steps = {"step": steps[0]}

    page = {"testcases": [{"name": "Login", "steps": steps}]}

    assert normalize_export(page) == {
        "testcases": [
            {"name": "Login", "steps": [{"step": "Open", "expectedResult": "y"}]}
        ]
    }
