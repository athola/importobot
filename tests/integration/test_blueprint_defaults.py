"""Suites rendered without a matching template pattern, and template loading."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from robot.run import run  # type: ignore[import-untyped]

from importobot import JsonToRobotConverter
from importobot.core.templates import configure_template_sources

TEMPLATE = """*** Settings ***
Library    SSHLibrary
Suite Setup    Open Connection    host.example    alias=Remote

*** Test Cases ***
Sample
    Switch Connection    Remote
    ${out}=    Execute Command    known --flag
"""


@pytest.fixture(autouse=True)
def template_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Start in an empty folder that holds one template."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "templates"
    folder.mkdir()
    (folder / "sample.robot").write_text(TEMPLATE, encoding="utf-8")
    return folder


def _convert(folder: Path, test_data: object) -> str:
    configure_template_sources([str(folder)])
    return JsonToRobotConverter().convert_json_data(
        {
            "name": "Run a task",
            "steps": [
                {"step": "Execute the command", "testData": test_data, "index": 0}
            ],
        }
    )


def test_local_commands_use_a_real_keyword(
    template_folder: Path, tmp_path: Path
) -> None:
    """The keyword for local commands exists and its library is imported."""
    suite = _convert(template_folder, "local: echo hi")
    path = tmp_path / "suite.robot"
    path.write_text(suite, encoding="utf-8")

    assert "${echo}=    Run    echo hi" in suite
    assert run(str(path), dryrun=True, output=None, log=None, report=None) == 0


@pytest.mark.parametrize(
    "command", ["http://x.io/a", "curl http://x.io/a", "a:b", "x::y -z"]
)
def test_a_colon_inside_a_command_names_no_connection(
    template_folder: Path, command: str
) -> None:
    """Only a word, a colon and a space choose where a command runs."""
    suite = _convert(template_folder, command)

    assert "Switch Connection    Remote" in suite
    assert f"Execute Command    {command}" in suite


def test_structured_test_data_does_not_stop_the_conversion(
    template_folder: Path,
) -> None:
    """Exports may hold an object where text is expected."""
    assert "Run a task" in _convert(template_folder, {"command": "uptime"})


def test_suite_setup_survives_the_template_cache(template_folder: Path) -> None:
    """The second run reads the template from the cache."""
    first = _convert(template_folder, "uptime")
    second = _convert(template_folder, "uptime")

    assert "Suite Setup    Open Connection    host.example    alias=Remote" in first
    assert second == first


def test_other_files_do_not_hide_the_templates(template_folder: Path) -> None:
    """A README next to the templates is skipped on its own."""
    expected = _convert(template_folder, "uptime")
    (template_folder / "0_README.md").write_text("# Templates", encoding="utf-8")

    assert _convert(template_folder, "uptime") == expected


WEB_LOGIN: dict[str, Any] = {
    "name": "Login",
    "steps": [
        {"step": "Enter username", "test_data": "username: testuser", "expected": ""},
        {"step": "Click login button", "test_data": "id: login-button"},
    ],
}


@pytest.mark.parametrize(
    "case",
    [
        WEB_LOGIN,
        {"name": "Click", "steps": [{"step": "Click the login button"}]},
        {
            "name": "Rows",
            "steps": [{"step": "Execute SQL query", "testData": "sql: SELECT 1"}],
        },
        {
            "name": "Mixed",
            "steps": [{"step": "Run it", "testData": "uptime"}, *WEB_LOGIN["steps"]],
        },
    ],
    ids=lambda case: case["name"],
)
def test_templates_for_commands_leave_other_suites_alone(
    template_folder: Path, case: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    """Steps a command template cannot express must not turn into log lines."""
    configure_template_sources([])
    normal = JsonToRobotConverter().convert_json_data(case)

    configure_template_sources([str(template_folder)])
    assert JsonToRobotConverter().convert_json_data(case) == normal
    assert "templates were not applied" in caplog.text


def test_a_template_for_the_whole_suite_is_still_used(template_folder: Path) -> None:
    """A template with this name replaces any suite, so using it is a choice."""
    (template_folder / "command_execution.robot").write_text(
        "*** Test Cases ***\nMine\n    Log    mine\n", encoding="utf-8"
    )
    configure_template_sources([str(template_folder)])

    assert "Log    mine" in JsonToRobotConverter().convert_json_data(WEB_LOGIN)


@pytest.mark.parametrize("data_field", ["testData", "test_data", "data"])
@pytest.mark.parametrize("result_field", ["expectedResult", "expected"])
def test_every_spelling_of_the_step_fields_is_read(
    template_folder: Path, data_field: str, result_field: str
) -> None:
    """Commands and expectations survive whatever the export calls them."""
    configure_template_sources([str(template_folder)])
    suite = JsonToRobotConverter().convert_json_data(
        {
            "name": "Run a task",
            "steps": [
                {"step": "Run it", data_field: "uptime -p", result_field: "up 2 days"}
            ],
        }
    )

    assert "Execute Command    uptime -p" in suite
    assert "up 2 days" in suite


def test_a_command_label_is_not_a_connection(template_folder: Path) -> None:
    """Exports often write "command: ..." before the command itself."""
    suite = _convert(template_folder, "command: uptime")

    assert "Switch Connection    Remote" in suite
    assert "Execute Command    uptime" in suite


def test_template_warning_names_the_test_and_not_its_steps(
    template_folder: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Imported step text can hold a password, so it stays out of the log."""
    case = {
        "name": "Restore the backup",
        "steps": [
            {"step": "Run it", "testData": "command: mysql --password=hunter2 db"},
            {"step": "Open page", "testData": "URL: https://bob:hunter2@example.com"},
        ],
    }
    configure_template_sources([str(template_folder)])
    JsonToRobotConverter().convert_json_data(case)

    assert "templates were not applied to Restore the backup" in caplog.text
    assert "hunter2" not in caplog.text
