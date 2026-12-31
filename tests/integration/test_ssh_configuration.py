"""SSH configuration steps must produce calls SSHLibrary accepts."""

from pathlib import Path

import pytest
from robot.running import TestSuite  # type: ignore[import-untyped]

from importobot.core.keywords.generators.ssh_keywords import SSHKeywordGenerator


@pytest.mark.parametrize(
    ("step", "data", "expected"),
    [
        (
            "Set client configuration",
            "timeout: 30, encoding: utf-8, term_type: xterm",
            "Set Client Configuration    encoding=utf-8    term_type=xterm"
            "    timeout=30",
        ),
        (
            "Set default configuration",
            "timeout=30s, prompt=$",
            "Set Default Configuration    timeout=30s    prompt=$",
        ),
        ("Set default configuration", "", "Set Default Configuration"),
    ],
)
def test_configuration_step(
    step: str, data: str, expected: str, tmp_path: Path
) -> None:
    """Options are passed by name and the library runs the keyword."""
    lines = SSHKeywordGenerator().generate_step_keywords(
        {"step": step, "test_data": data}
    )
    assert lines[-1] == expected

    suite = TestSuite.from_string(
        "*** Settings ***\nLibrary    SSHLibrary\n*** Test Cases ***\nT\n"
        f"    Open Connection    localhost\n    {expected}\n"
    )
    result = suite.run(output=str(tmp_path / "output.xml"), console="none")
    assert result.suite.passed, result.suite.tests[0].message
