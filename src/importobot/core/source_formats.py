"""Translate platform exports into the structure the parser understands.

Each platform names its lists of cases and its step fields differently. The
functions here recognize those shapes by their fields, so a file exported by
hand and one downloaded through the API convert the same way.
"""

from collections.abc import Iterator
from typing import Any

from importobot import exceptions
from importobot.core.constants import (
    TEST_CASE_WRAPPER_FIELD_NAMES,
    TEST_CONTAINER_FIELD_NAMES,
)
from importobot.core.field_definitions import (
    TEST_NAME_FIELDS,
    has_field,
    is_test_case,
)

# Lists of cases as named by TestRail, Jira/Xray, Zephyr, and TestLink
_ROW_FIELDS = ("cases", "issues", "results", "values", "data", "items")
# Objects some servers wrap around a page of results
_ENVELOPE_FIELDS = ("value", "response", "content")
_TESTLINK_SUITE_FIELDS = frozenset({"testsuites", "testsuite"})
_TESTLINK_CASE_FIELDS = frozenset({"testcase", "testcases"})
_JIRA_STEP_FIELDS = {
    "step": ("action", "step"),
    "testData": ("data", "testdata"),
    "expectedResult": ("result", "expected result", "expectedresult", "expected"),
}


def normalize_export(data: dict[str, Any]) -> dict[str, Any]:
    """Return the data with platform-specific cases translated.

    Data that is already in the converter's own structure is returned as is.
    The input is never modified.

    Raises:
        ValidationError: If the data holds only records without test steps.
    """
    if not isinstance(data, dict):
        return data

    translated = _translate_case(data)
    if translated is not data:
        return dict(translated)

    for key, value in data.items():
        if key.lower() in TEST_CONTAINER_FIELD_NAMES and isinstance(value, list):
            return {**data, key: _translate_rows(value)}

    if any(key.lower() in TEST_CASE_WRAPPER_FIELD_NAMES for key in data):
        return data

    cases = list(_platform_cases(data))
    if cases:
        return {"testCases": cases}
    if data.get("runs"):
        raise exceptions.ValidationError(
            "TestRail runs contain no test steps. Export or fetch the cases "
            "instead, for example with the get_cases endpoint."
        )
    return data


def _translate_rows(rows: list[Any]) -> list[Any]:
    """Translate listed cases, expanding any entry that is a page of cases."""
    cases: list[Any] = []
    for row in rows:
        nested = list(_platform_cases(row)) if isinstance(row, dict) else []
        cases.extend(nested or [_translate_case(row)])
    if cases and not any(is_test_case(case) for case in cases):
        raise exceptions.ValidationError(
            "None of the listed items look like a test case. Each one needs a "
            "name, a description, or steps."
        )
    return cases


def _platform_cases(data: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield the cases held by a page of results or a tree of suites."""
    # A named record is a case whose own fields may be called "data" or "results"
    if has_field(data, TEST_NAME_FIELDS):
        return

    for field in _ROW_FIELDS:
        rows = data.get(field)
        if isinstance(rows, list) and rows:
            yield from _cases_in_rows(rows)
            return

    for field, value in data.items():
        if field.lower() in _TESTLINK_SUITE_FIELDS:
            yield from _testlink_cases(value)
        elif field in _ENVELOPE_FIELDS and isinstance(value, dict):
            yield from _platform_cases(value)
        elif field.lower() in TEST_CONTAINER_FIELD_NAMES and isinstance(value, list):
            yield from _cases_in_rows(value)


def _cases_in_rows(rows: list[Any]) -> Iterator[dict[str, Any]]:
    """Yield the cases in a list of cases or of TestLink suites."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        suite_cases = list(_testlink_cases(row))
        if suite_cases:
            yield from suite_cases
        elif is_test_case(case := _translate_case(row)):
            yield case


def _translate_case(case: Any) -> Any:
    """Translate one case, or return it unchanged if it needs no translation."""
    if not isinstance(case, dict):
        return case
    if "custom_steps_separated" in case or "custom_steps" in case:
        return _from_testrail(case)
    if isinstance(case.get("fields"), dict):
        return _from_jira(case)
    return case


def _from_testrail(case: dict[str, Any]) -> dict[str, Any]:
    """Translate a TestRail case using either of its step templates."""
    consumed = {"custom_steps_separated", "custom_steps", "custom_expected"}
    translated = {key: value for key, value in case.items() if key not in consumed}
    if "custom_preconds" in translated:
        translated["precondition"] = translated.pop("custom_preconds")

    steps = [
        {
            "step": _text(step.get("content")),
            "testData": _text(step.get("additional_info")),
            "expectedResult": _text(step.get("expected")),
        }
        for step in case.get("custom_steps_separated") or []
        if isinstance(step, dict)
    ]
    if not steps:
        lines = [line.strip() for line in _text(case.get("custom_steps")).splitlines()]
        steps = [{"step": line} for line in lines if line]
        if steps:
            steps[-1]["expectedResult"] = _text(case.get("custom_expected"))
    return {**translated, "steps": steps}


def _from_jira(issue: dict[str, Any]) -> dict[str, Any]:
    """Translate a Jira issue whose Xray steps sit in a custom field."""
    fields = issue["fields"]
    translated: dict[str, Any] = {
        "name": _text(fields.get("summary")) or _text(issue.get("key")),
        "description": _text(fields.get("description")),
        "key": issue.get("key"),
        "labels": fields.get("labels"),
        "priority": _text(fields.get("priority")),
    }
    steps = next(filter(None, map(_jira_steps, fields.values())), [])
    return {
        **{key: value for key, value in translated.items() if value},
        "steps": steps or _jira_steps(issue),
    }


def _jira_steps(value: Any) -> list[dict[str, str]]:
    """Return the Xray steps held by a field, or an empty list."""
    if isinstance(value, dict):
        value = value.get("steps")
    if not isinstance(value, list):
        return []

    steps = []
    for entry in value:
        if not isinstance(entry, dict):
            return []
        source = entry["fields"] if isinstance(entry.get("fields"), dict) else entry
        lowered = {str(key).lower(): _text(item) for key, item in source.items()}
        step = {
            target: next((lowered[name] for name in names if lowered.get(name)), "")
            for target, names in _JIRA_STEP_FIELDS.items()
        }
        if step["step"]:
            steps.append(step)
    return steps


def _testlink_cases(node: Any) -> Iterator[dict[str, Any]]:
    """Yield every case in a tree of TestLink suites."""
    if isinstance(node, list):
        for item in node:
            yield from _testlink_cases(item)
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        if key.lower() in _TESTLINK_CASE_FIELDS:
            for case in value if isinstance(value, list) else [value]:
                if isinstance(case, dict):
                    yield _from_testlink(case)
        elif key.lower() in _TESTLINK_SUITE_FIELDS:
            yield from _testlink_cases(value)


def _from_testlink(case: dict[str, Any]) -> dict[str, Any]:
    """Translate a TestLink case, whose steps are nested one level deeper."""
    steps = case.get("steps")
    entries = steps.get("step") if isinstance(steps, dict) else steps
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list):
        return case
    return {
        **case,
        "steps": [
            {
                "step": _text(entry["actions"]),
                "expectedResult": _text(entry.get("expectedresults")),
            }
            if "actions" in entry
            else entry
            for entry in entries
            if isinstance(entry, dict)
        ],
    }


def _text(value: Any) -> str:
    """Return the plain text of a field that may be a rich-text object."""
    if value is None:
        return ""
    if isinstance(value, dict):
        for key in ("raw", "text", "value", "name"):
            if isinstance(value.get(key), str):
                return str(value[key])
        return _text(value.get("content"))
    if isinstance(value, list):
        return "\n".join(filter(None, map(_text, value)))
    return str(value)


__all__ = ["normalize_export"]
