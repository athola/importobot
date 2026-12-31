"""Translate platform exports into the structure the parser understands.

Each platform names its lists of cases and its step fields differently. The
functions here recognize those shapes by their fields, so a file exported by
hand and one downloaded through the API convert the same way.
"""

from typing import Any

from importobot import exceptions
from importobot.core.constants import (
    STEPS_FIELD_NAME,
    TEST_CASE_WRAPPER_FIELD_NAMES,
    TEST_CONTAINER_FIELD_NAMES,
)
from importobot.core.field_definitions import (
    TEST_NAME_FIELDS,
    TEST_STEP_FIELDS,
    has_field,
    is_test_case,
)
from importobot.core.parsers import (
    GenericTestFileParser,
    own_steps,
    steps_in_field,
)

# Fields that hold test cases, whatever else is in the record
_CASE_FIELDS = TEST_CONTAINER_FIELD_NAMES | TEST_CASE_WRAPPER_FIELD_NAMES | {"cases"}
# Fields that hold suites of test cases
_SUITE_FIELDS = frozenset(
    {"testsuites", "testsuite", "test_suites", "test_suite", "suites", "folders"}
)
# Fields of a page of results, which mean something else in a test case
_PAGE_FIELDS = frozenset({"issues", "results", "values", "data", "items"})
# Objects some servers wrap around a page of results
_ENVELOPE_FIELDS = frozenset({"value", "response", "content"})
_RESULT_FIELDS = _PAGE_FIELDS | _ENVELOPE_FIELDS | {"cases"}
_JIRA_STEP_FIELDS = {
    "step": ("action", "step"),
    "testData": ("data", "testdata"),
    "expectedResult": ("result", "expected result", "expectedresult", "expected"),
}


def normalize_export(data: dict[str, Any]) -> dict[str, Any]:
    """Return the data as test cases whose steps are lists of objects.

    Platform-specific cases are translated, nested suites are flattened into
    one list, and steps written as text become objects. The input is never
    modified.

    Raises:
        ValidationError: If the data holds suites or records without test cases.
    """
    if not isinstance(data, dict):
        return data
    normalized: dict[str, Any] = _with_readable_steps(_with_flat_cases(data))
    return normalized


def _with_readable_steps(data: Any) -> Any:
    """Return a copy in which every step is an object."""
    if isinstance(data, list):
        return [_with_readable_steps(item) for item in data]
    if not isinstance(data, dict):
        return data

    result = {}
    for name, value in data.items():
        steps = steps_in_field(name, value)
        if not steps:
            result[name] = _with_readable_steps(value)
        elif name.lower() in TEST_STEP_FIELDS:
            result[name] = steps
        else:
            script = value if isinstance(value, dict) else {}
            rest = {key: item for key, item in script.items() if key != "text"}
            result[name] = {**rest, STEPS_FIELD_NAME: steps}
    return result


def _with_flat_cases(data: dict[str, Any]) -> dict[str, Any]:
    """Return the data with every test case in a list the parser reads."""
    translated = _translate_case(data)
    if translated is not data:
        return dict(translated)

    # A single wrapped case stays in its wrapper
    data = {
        name: _translate_case(value)
        if name.lower() in TEST_CASE_WRAPPER_FIELD_NAMES
        else value
        for name, value in data.items()
    }
    found = _nested_cases(
        {
            name: value
            for name, value in data.items()
            if not _is_wrapped_case(name, value)
        }
    )
    if not found:
        _require_test_case(data)
        return data
    if own_steps(data):
        return {"testCases": _cases_of(data, False)}

    lists: dict[str, list[dict[str, Any]]] = {}
    for name, cases in found.items():
        key = name if name.lower() in TEST_CONTAINER_FIELD_NAMES else "testCases"
        lists.setdefault(key, []).extend(cases)
    fields = {name.lower() for name in found}
    if fields <= _RESULT_FIELDS and not has_field(data, TEST_NAME_FIELDS):
        # The rest describes the page of results, not the tests
        return {**lists}
    kept = {name: value for name, value in data.items() if name not in found}
    return {**kept, **lists}


def _is_wrapped_case(name: str, value: Any) -> bool:
    return name.lower() in TEST_CASE_WRAPPER_FIELD_NAMES and is_test_case(value)


def _nested_cases(record: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Map each field that holds test cases to those cases."""
    has_steps = bool(own_steps(record))
    found = {}
    for name, value in record.items():
        field = name.lower()
        holds_cases = field in _CASE_FIELDS
        # A test with steps may still list links or data sets beside them
        if has_steps and not holds_cases and field not in _SUITE_FIELDS:
            continue
        is_page = field in _PAGE_FIELDS and not has_field(record, TEST_NAME_FIELDS)
        needs_steps = has_steps or not (holds_cases or is_page)
        rows = _rows(field, value)
        if not needs_steps and (holds_cases or rows):
            _reject_other_items(name, value)

        cases = [case for row in rows for case in _cases_of(row, needs_steps)]
        if not needs_steps and cases and not any(map(is_test_case, cases)):
            if holds_cases and isinstance(value, list):
                raise exceptions.ValidationError(
                    f"None of the items in '{name}' look like a test case. Each "
                    "one needs a name, a description, or steps."
                )
            continue
        if cases:
            found[name] = cases
    return found


def _rows(field: str, value: Any) -> list[dict[str, Any]]:
    """Return the records in a field that may hold cases, suites or a page."""
    if isinstance(value, dict):
        known = _CASE_FIELDS | _SUITE_FIELDS | _ENVELOPE_FIELDS
        return [value] if field in known else []
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _cases_of(record: dict[str, Any], needs_steps: bool) -> list[dict[str, Any]]:
    """Return the cases below a suite or page, or the record if it is a case."""
    translated = _translate_case(record)
    found = _nested_cases(record) if translated is record else {}
    if not found:
        is_case = own_steps(translated) or not (needs_steps or _is_empty_page(record))
        return [translated] if is_case else []

    cases = [
        _with_suite_tags(case, record) for group in found.values() for case in group
    ]
    if own_steps(record):
        cases.insert(0, {k: v for k, v in record.items() if k not in found})
    return cases


def _with_suite_tags(case: dict[str, Any], suite: dict[str, Any]) -> dict[str, Any]:
    """Return the case with the tags of its suite, which is not kept."""
    tags = _as_list(suite.get("tags")) + _as_list(suite.get("labels"))
    return {**case, "tags": tags + _as_list(case.get("tags"))} if tags else case


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value] if value else []


def _is_empty_page(record: dict[str, Any]) -> bool:
    return not has_field(record, TEST_NAME_FIELDS) and any(
        value == [] and name.lower() in _CASE_FIELDS | _PAGE_FIELDS
        for name, value in record.items()
    )


def _reject_other_items(name: str, value: Any) -> None:
    """Refuse a list of cases with entries that would have to be skipped."""
    for number, item in enumerate(value if isinstance(value, list) else [], 1):
        if not isinstance(item, dict):
            raise exceptions.ValidationError(
                f"No test cases found in '{name}': it lists {type(item).__name__} "
                "values."
                if not any(isinstance(row, dict) for row in value)
                else f"Item {number} of '{name}' is not a test case but a "
                f"{type(item).__name__}."
            )


def _require_test_case(data: dict[str, Any]) -> None:
    """Refuse data in which a suite or page turned out to hold no cases."""
    if data.get("runs"):
        raise exceptions.ValidationError(
            "TestRail runs contain no test steps. Export or fetch the cases "
            "instead, for example with the get_cases endpoint."
        )
    if GenericTestFileParser().find_steps(data):
        return
    is_page = not has_field(data, TEST_NAME_FIELDS)
    for name, value in data.items():
        field = name.lower()
        if (
            (field in _CASE_FIELDS and not value)
            or (field in _SUITE_FIELDS and isinstance(value, list))
            or (field in _PAGE_FIELDS and is_page and value == [])
        ):
            raise exceptions.ValidationError(f"No test cases found in '{name}'.")


def _translate_case(case: Any) -> Any:
    """Translate one case, or return it unchanged if it needs no translation."""
    if not isinstance(case, dict):
        return case
    if "custom_steps_separated" in case or "custom_steps" in case:
        return _from_testrail(case)
    if isinstance(case.get("fields"), dict):
        return _from_jira(case)
    return _from_testlink(case)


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
        if isinstance(step, dict)
        else step
        for step in case.get("custom_steps_separated") or []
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
    named_steps = isinstance(value, dict)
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
        steps.append(step)
    # Other fields hold lists as well, so one of the entries must have an action
    return steps if named_steps or any(step["step"] for step in steps) else []


def _from_testlink(case: dict[str, Any]) -> dict[str, Any]:
    """Translate a TestLink case, or return it unchanged if it is not one."""
    steps = case.get("steps")
    if isinstance(steps, dict) and "step" in steps:
        entries = _as_list(steps["step"])
    elif isinstance(steps, dict) and all(isinstance(v, dict) for v in steps.values()):
        # Some exports key the steps by their number
        entries = list(steps.values())
    elif isinstance(steps, list) and any(map(_is_testlink_step, steps)):
        entries = steps
    else:
        return case
    return {
        **case,
        "steps": [
            {
                "step": _text(entry["actions"]),
                "expectedResult": _text(entry.get("expectedresults")),
            }
            if _is_testlink_step(entry)
            else entry
            for entry in entries
        ],
    }


def _is_testlink_step(entry: Any) -> bool:
    return isinstance(entry, dict) and "actions" in entry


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
