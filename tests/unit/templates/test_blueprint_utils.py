"""Unit tests for blueprint utility helpers."""

from importobot.core.templates.blueprints import utils


def test_iter_step_text_collects_fields() -> None:
    step = {
        "description": "desc",
        "action": "act",
        "expectedResult": "result",
    }
    collected = list(utils.iter_step_text(step))
    assert collected == ["desc", "act", "result"]


def test_format_test_name_prefers_name() -> None:
    test_case = {"key": "TC-1", "name": "Log in"}
    assert utils.format_test_name(test_case) == "Log in"
    del test_case["name"]
    assert utils.format_test_name(test_case) == "TC-1"


def test_resolve_cli_command_prefers_name_if_available() -> None:
    test_case = {"name": "default"}
    context = {"command": "touch"}
    assert utils.resolve_cli_command(test_case, context) == "default"
