"""Suites rendered without a matching template pattern, and template loading."""

from __future__ import annotations

from pathlib import Path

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
