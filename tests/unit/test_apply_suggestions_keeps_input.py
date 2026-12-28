"""Applying suggestions fills gaps; it never rewrites what the author wrote."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from importobot.core.converter import apply_conversion_suggestions


def _apply(data: Any) -> Any:
    original = copy.deepcopy(data)
    improved, _ = apply_conversion_suggestions(data)
    assert data == original
    return improved


def _case(**step: str) -> dict[str, Any]:
    return {"name": "A", "description": "B", "steps": [step]}


@pytest.mark.parametrize(
    "text",
    [
        "echo (date) [x] <out>",
        "Verify the value equals 5",
        "Check that the list contains Bob",
        "Convert the total to an integer",
        "Log the result in the journal",
    ],
)
@pytest.mark.parametrize("field", ["step", "testData", "expectedResult"])
def test_step_text_is_kept(field: str, text: str) -> None:
    """Wording and punctuation of a step stay as written."""
    step = {"step": "Do it", "testData": "x: 1", "expectedResult": "ok", field: text}
    scripted = {"name": "A", "testScript": {"steps": [step]}}

    assert _apply(_case(**step))["steps"] == [step]
    assert _apply(scripted)["testScript"] == {"steps": [step]}


@pytest.mark.parametrize(
    "case",
    [
        _case(step="Open page", expectedResult="ok"),
        {"name": "A", "Steps": [{"step": "Go", "expectedResult": "ok"}]},
        {"name": "A", "details": {"steps": [{"step": "Go", "expectedResult": "ok"}]}},
    ],
)
def test_existing_steps_get_no_invented_script(case: dict[str, Any]) -> None:
    """Steps outside a testScript are steps too."""
    improved = _apply(case)

    assert "testScript" not in improved
    assert {key: improved[key] for key in case} == case


def test_testrail_steps_get_no_invented_script() -> None:
    """Steps under a platform's own field name are found as well."""
    improved = _apply(
        {"name": "A", "custom_steps_separated": [{"content": "Go", "expected": "ok"}]}
    )

    assert "testScript" not in improved
    assert [step["step"] for step in improved["steps"]] == ["Go"]


def test_wrapped_test_case_is_improved_inside_its_wrapper() -> None:
    """Defaults belong to the test case, not to the object around it."""
    improved = _apply({"testCase": {"name": "A", "steps": [{"step": "Go"}]}})

    assert list(improved) == ["testCase"]
    assert improved["testCase"]["name"] == "A"
    assert improved["testCase"]["description"]


def test_missing_expected_result_is_not_invented() -> None:
    """An invented result would be checked on the page by the converted test."""
    steps = [{"step": "Verify the page"}]

    assert _apply({"name": "A", "testScript": {"steps": steps}})["testScript"] == {
        "steps": steps
    }


def test_only_variable_names_become_parameters() -> None:
    """Text in brackets is not a parameter unless it looks like a name."""
    improved = _apply(
        _case(step="Go", testData="{user_id} <br /> [see note 1] {'a': 1} ${host}")
    )

    assert sorted(item["name"] for item in improved["parameters"]) == [
        "host",
        "user_id",
    ]


def test_an_empty_case_keeps_its_fields() -> None:
    """No parameters are needed when none are used."""
    assert "parameters" not in _apply(_case(step="Go", expectedResult="ok"))
