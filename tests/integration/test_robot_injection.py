"""Imported text must never add keywords to the generated suite."""

import ast
from typing import Any

import pytest
from robot.api.parsing import KeywordCall, TestCase, Token, get_model
from robot.variables import (  # type: ignore[import-untyped]
    Variables,
    search_variable,
)

import importobot

INJECTED = "Run Process"
PAYLOAD = f"    {INJECTED}    pwned"
LINE_BREAKS = {
    "LF": "\n",
    "CR": "\r",
    "CRLF": "\r\n",
    "VT": "\v",
    "FF": "\f",
    "FS": "\x1c",
    "GS": "\x1d",
    "RS": "\x1e",
    "NEL": "\x85",
    "LS": "\u2028",
    "PS": "\u2029",
}
STEPS = [
    "Open browser",
    "Navigate to url",
    "Click button",
    "Verify page content",
    "Execute sql query",
    "Insert record",
    "Send GET request",
    "Create file",
    "Create file on remote server",
    "Execute remote command",
    "Run command",
    "Log message",
    "Compare values",
    "Something else",
]
TEST_DATA = [
    "x{}",
    "value: x{}",
    "url: x{}",
    "command: x{}",
    "content: x{}, path: /a",
    "file: /a content: x{}",
    "query: x{}",
    "text=x{}",
    "a: x{}, b: y",
]


@pytest.fixture(params=["generic", "blueprint"])
def renderer(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Run a test through both ways the converter renders a suite."""
    switch = "DISABLE" if request.param == "generic" else "FORCE"
    monkeypatch.setenv(f"IMPORTOBOT_{switch}_BLUEPRINTS", "1")
    return str(request.param)


def _convert(test_case: dict[str, Any]) -> ast.AST:
    robot = importobot.JsonToRobotConverter().convert({"testCases": [test_case]})
    model: ast.AST = get_model(robot)
    return model


def _injected(model: ast.AST) -> list[str]:
    calls = [n.keyword for n in ast.walk(model) if isinstance(n, KeywordCall)]
    return [keyword for keyword in calls if keyword and INJECTED in keyword]


def _step(step: str, data: str = "", expected: str = "") -> dict[str, str]:
    return {"step": step, "testData": data, "expectedResult": expected}


@pytest.mark.usefixtures("renderer")
@pytest.mark.parametrize("line_break", LINE_BREAKS.values(), ids=LINE_BREAKS)
class TestLineBreaks:
    """A line break in imported text stays inside the value it came from."""

    @pytest.mark.parametrize("step", STEPS)
    def test_step_fields(self, line_break: str, step: str) -> None:
        """Step, test data and expected result cannot start a keyword."""
        attack = line_break + PAYLOAD
        steps = [_step(step + attack, "value: a"), _step(step, "value: a", attack)]
        steps += [_step(step, data.format(attack)) for data in TEST_DATA]

        for candidate in steps:
            model = _convert({"name": "T", "steps": [candidate]})
            assert _injected(model) == [], candidate

    @pytest.mark.parametrize(
        "field",
        [
            "name",
            "key",
            "description",
            "objective",
            "priority",
            "category",
            "labels",
            "tags",
            "requirement",
            "evidences",
        ],
    )
    def test_metadata_fields(self, line_break: str, field: str) -> None:
        """Test case metadata cannot start a keyword."""
        value = "x" + line_break + PAYLOAD
        for candidate in (value, [value]):
            case = {"name": "T", "steps": [_step("Run command", "ls")]}
            assert _injected(_convert({**case, field: candidate})) == []


@pytest.mark.usefixtures("renderer")
@pytest.mark.parametrize(
    "name",
    [
        f"T{PAYLOAD}",
        f"T\t{INJECTED}\tpwned",
        f"T\u00a0\u00a0{INJECTED}\u00a0\u00a0pwned",
        f"| T | {INJECTED} | pwned |",
        "*** Keywords ***",
        "# T",
        "... T",
    ],
)
def test_name_stays_a_name(name: str) -> None:
    """A test name cannot carry a keyword, open a section or vanish."""
    model = _convert({"name": name, "steps": [_step("Run command", "ls")]})

    assert _injected(model) == []
    assert len([n for n in ast.walk(model) if isinstance(n, TestCase)]) == 1


@pytest.mark.parametrize(
    "content",
    [
        "%{HOME}",
        "@{HOME}",
        "&{HOME}",
        "${TEST NAME}",
        "${test_name}",
        "${SUITE DOCUMENTATION}",
        "{TEST_NAME}",
        "{ TEST_NAME }",
        "${PREV TEST MESSAGE}",
        "a\u00a0\u00a0b",
        "a\u2028b",
        '{"key": "value"}',
    ],
)
def test_remote_file_content_is_literal(content: str) -> None:
    """File content reaches the remote shell exactly as it was imported."""
    case = {
        "name": "it's",
        "steps": [
            _step("Create file on remote server", f"file: /a content: {content}")
        ],
    }
    calls = [n for n in ast.walk(_convert(case)) if isinstance(n, KeywordCall)]
    command = next(c for c in calls if c.keyword == "Execute Command")

    assert len(command.args) == 1
    resolved = Variables().replace_scalar(command.args[0])
    assert resolved == f"printf '%s' '{content}' > /a"


@pytest.mark.usefixtures("renderer")
@pytest.mark.parametrize(
    "expression",
    [
        "${{pwn()}}",
        "@{{pwn()}}",
        "&{{pwn()}}",
        "${TEST NAME.__class__.pwn()}",
        "${ {pwn()} }",
        "\\${{pwn()}}",
        "%{X=${{pwn()}}}",
        "${{\npwn()}}",
    ],
)
@pytest.mark.parametrize(
    "field", ["name", "description", "tags", "requirement", "step", "data", "expected"]
)
def test_python_is_not_evaluated(expression: str, field: str) -> None:
    """Robot Framework finds no Python to evaluate in imported text."""
    text = f"contains {expression}"
    step = _step(
        text if field == "step" else "Log message",
        text if field == "data" else "message: hi",
        text if field == "expected" else "",
    )
    case: dict[str, Any] = {"name": "T", "steps": [step]}
    if field in ("name", "description", "tags", "requirement"):
        case[field] = [text] if field == "tags" else text

    for statement in ast.walk(_convert(case)):
        for token in getattr(statement, "tokens", ()):
            if token.type in (Token.COMMENT, Token.SEPARATOR, Token.EOL):
                continue
            rest = token.value
            while match := search_variable(rest, ignore_errors=True):
                if match.identifier == "%":
                    # The default of an environment variable is plain text.
                    rest = str(match.base) + match.after
                    continue
                assert "pwn" not in str(match.match), token.value
                rest = match.after


@pytest.mark.usefixtures("renderer")
def test_plain_variables_still_work() -> None:
    """Variables the test author wrote stay live."""
    case = {"name": "T", "steps": [_step("Run command", "echo ${user.name} ${5}")]}
    calls = [n for n in ast.walk(_convert(case)) if isinstance(n, KeywordCall)]

    assert any("${user.name} ${5}" in " ".join(call.args) for call in calls)


def test_description_stays_one_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    """A logged description cannot add arguments to Log."""
    monkeypatch.setenv("IMPORTOBOT_FORCE_BLUEPRINTS", "1")
    steps = [_step("Run it", "ls"), _step("note    html=True"), _step("a\tb")]
    calls = [
        n
        for n in ast.walk(_convert({"name": "T", "steps": steps}))
        if isinstance(n, KeywordCall) and n.keyword == "Log"
    ]
    assert [call.args for call in calls] == [("note html=True",), ("a b",)]
