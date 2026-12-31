"""Templates given to one CLI run must not affect the next."""

import json
from pathlib import Path

import pytest

from importobot.__main__ import main

TEMPLATE = """*** Test Cases ***
Example
    Switch Connection    Remote
    ${out}=    Execute Command    uptime
"""


def _convert(monkeypatch: pytest.MonkeyPatch, *args: str) -> str:
    monkeypatch.setattr("sys.argv", ["importobot", "in.json", "out.robot", *args])
    main()
    return Path("out.robot").read_text(encoding="utf-8")


def test_templates_do_not_carry_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run without templates renders the same before and after one with them."""
    monkeypatch.chdir(tmp_path)
    case = {"name": "T", "steps": [{"step": "Run command", "testData": "uptime"}]}
    Path("in.json").write_text(json.dumps({"testCases": [case]}), encoding="utf-8")
    Path("t.robot").write_text(TEMPLATE, encoding="utf-8")

    before = _convert(monkeypatch)
    with_template = _convert(monkeypatch, "--robot-template", "t.robot")
    after = _convert(monkeypatch)

    assert with_template != before
    assert after == before
