"""Native platform payloads convert with their steps, or fail loudly."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from importobot import JsonToRobotConverter, exceptions
from importobot.__main__ import main
from importobot.integrations.clients import BaseAPIClient


def _testrail_case(word: str) -> dict[str, Any]:
    return {
        "id": 1,
        "title": f"Case {word}",
        "section_id": 1,
        "custom_preconds": "User exists",
        "custom_steps_separated": [
            {
                "content": "Log message",
                "additional_info": f"message: {word}",
                "expected": f"{word} is shown",
            }
        ],
    }


def _jira_issue(word: str, steps: Any) -> dict[str, Any]:
    return {
        "key": "PRJ-1",
        "fields": {
            "summary": f"Case {word}",
            "description": "From Jira",
            "issuetype": {"name": "Test"},
            "customfield_10042": steps,
        },
    }


JIRA_STEP_SHAPES: dict[str, Callable[[str], Any]] = {
    "plain": lambda w: {
        "steps": [{"action": "Log message", "data": f"message: {w}", "result": "ok"}]
    },
    "raw": lambda w: [
        {
            "index": 1,
            "step": {"raw": "Log message", "rendered": "<p>Log message</p>"},
            "data": {"raw": f"message: {w}"},
            "result": {"raw": "ok"},
        }
    ],
    "fields": lambda w: {
        "steps": [
            {
                "fields": {
                    "Action": "Log message",
                    "Data": f"message: {w}",
                    "Expected Result": "ok",
                }
            }
        ]
    },
}


def _payloads(word: str) -> dict[str, dict[str, Any]]:
    step = {"step": "Log message", "testData": f"message: {word}"}
    zephyr = {"key": "Z-1", "name": f"Case {word}", "testScript": {"steps": [step]}}
    testlink = {
        "name": f"Case {word}",
        "steps": {
            "step": [
                {
                    "step_number": 1,
                    "actions": f"Log message: {word}",
                    "expectedresults": "ok",
                }
            ]
        },
    }
    return {
        "testrail cases": {"offset": 0, "cases": [_testrail_case(word)], "_links": {}},
        "testrail tests": {"tests": [_testrail_case(word)]},
        "testrail single": _testrail_case(word),
        "zephyr results": {"results": [zephyr], "total": 1},
        "zephyr values": {"values": [zephyr], "isLast": True},
        "zephyr nested": {"value": {"results": [zephyr]}},
        "testlink suites": {
            "testsuites": {
                "testsuite": {"name": "Suite", "testsuite": [{"testcase": testlink}]}
            }
        },
        "testlink data": {"data": [{"id": 1, "name": "S", "testcases": [testlink]}]},
        **{
            f"jira {shape}": {"issues": [_jira_issue(word, build(word))], "total": 1}
            for shape, build in JIRA_STEP_SHAPES.items()
        },
    }


@pytest.mark.parametrize("shape", sorted(_payloads("x")))
def test_native_payload_keeps_name_and_steps(shape: str) -> None:
    """Every documented platform converts from the shape it exports."""
    robot = JsonToRobotConverter().convert_json_data(_payloads("alpha")[shape])

    assert "\nCase alpha\n" in robot
    assert "alpha" in robot.split("Case alpha", 1)[1]
    assert "No Operation" not in robot


@pytest.mark.parametrize("shape", sorted(_payloads("x")))
def test_saved_pages_convert_together(shape: str, tmp_path: Path) -> None:
    """A multi-page download is saved as a list of pages."""
    pages = [_payloads(word)[shape] for word in ("alpha", "bravo")]
    source, suite = tmp_path / "pages.json", tmp_path / "out.robot"
    source.write_text(json.dumps(pages), encoding="utf-8")

    JsonToRobotConverter().convert_file(str(source), str(suite))

    robot = suite.read_text(encoding="utf-8")
    assert [line for line in robot.splitlines() if line.startswith("Case")] == [
        "Case alpha",
        "Case bravo",
    ]
    assert "Unnamed Test" not in robot


def test_testrail_text_steps_become_one_step_per_line() -> None:
    """The plain text template holds all steps in one field."""
    case = {
        "title": "Case",
        "custom_steps": "Log message: alpha\r\nLog message: bravo\n",
        "custom_expected": "All shown",
    }

    robot = JsonToRobotConverter().convert_json_data({"cases": [case]})

    assert robot.index("message: alpha") < robot.index("message: bravo")
    assert "# Expected Result: All shown" in robot


def test_testrail_runs_are_refused_with_advice() -> None:
    """Runs hold no steps, so there is nothing to convert."""
    with pytest.raises(exceptions.ConversionError, match="get_cases"):
        JsonToRobotConverter().convert_json_data({"runs": [{"id": 1, "name": "R"}]})


@pytest.mark.parametrize("payload", [{"testCases": [{"a": 1}, {"b": 2}]}])
def test_items_that_are_not_test_cases_are_refused(payload: dict[str, Any]) -> None:
    """They used to become passing tests called "Unnamed Test"."""
    with pytest.raises(exceptions.ConversionError, match="test case"):
        JsonToRobotConverter().convert_json_data(payload)


def test_input_is_not_modified() -> None:
    """Callers keep their own data."""
    payload = _payloads("alpha")["testrail cases"]
    before = json.dumps(payload)

    JsonToRobotConverter().convert_json_data(payload)

    assert json.dumps(payload) == before


@pytest.mark.parametrize("fmt", ["testrail", "jira_xray", "testlink", "zephyr"])
def test_fetch_then_convert_end_to_end(
    fmt: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two fetched pages reach the suite through the real command."""
    words = {"alpha": "A", "bravo": "B"}

    class Response:
        status_code = 200
        text = ""

        def __init__(self, payload: Any) -> None:
            self.payload = payload
            self.headers: dict[str, str] = {}

        def json(self) -> Any:
            """Return the page."""
            return self.payload

    def rows(word: str) -> dict[str, Any]:
        found = _payloads(word)[
            {
                "testrail": "testrail cases",
                "jira_xray": "jira plain",
                "testlink": "testlink data",
                "zephyr": "zephyr results",
            }[fmt]
        ]
        key = next(k for k, v in found.items() if isinstance(v, list))
        for row in found[key]:
            row["id"] = row["key"] = words[word]
        return found

    def request(_self: Any, _method: str, _url: str, **options: Any) -> Response:
        params = options.get("params") or options.get("json") or {}
        if "key IN" in str(params.get("query")):
            word = "alpha" if '"A"' in params["query"] else "bravo"
            return Response(rows(word))
        start = params.get("offset") or params.get("startAt") or params.get("next") or 0
        payload = rows("bravo" if start else "alpha")
        payload.update(total=2, next=None if start else "more")
        payload["_links"] = {"next": None if start else "/x&offset=1"}
        return Response(payload)

    monkeypatch.setattr(BaseAPIClient, "_request", request)
    monkeypatch.setattr(
        "importobot.integrations.clients.zephyr.ZephyrClient._try_pattern",
        lambda _self, _pattern, _project, strategies: strategies[0],
    )
    monkeypatch.setattr(
        "importobot.integrations.clients.zephyr.ZephyrClient._detect_optimal_page_size",
        lambda *_args: None,
    )
    suite = tmp_path / "suite.robot"
    monkeypatch.setattr(
        "sys.argv",
        f"importobot --fetch-format {fmt} --api-url https://x.example/api "
        f"--tokens tok-1234567890 --api-user me --project PRJ --no-suggestions "
        f"--input-dir {tmp_path} --output {suite}".split(),
    )

    main()

    robot = suite.read_text(encoding="utf-8")
    for word in words:
        assert word in robot.split(f"Case {word}", 1)[1]
