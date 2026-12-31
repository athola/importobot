"""What a command prints, writes and returns agree with each other."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from robot.api import TestSuite

from importobot import exceptions
from importobot.__main__ import main
from importobot.core.converter import JsonToRobotConverter, apply_conversion_suggestions
from importobot.core.schema_parser import get_schema_registry
from importobot.utils import json_utils

CASE = {"name": "T", "steps": [{"step": "Log it", "testData": "message: hi"}]}


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every command in an empty folder."""
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Run the command and return its exit code."""

    def run(*args: str) -> int:
        monkeypatch.setattr("sys.argv", ["importobot", *args])
        try:
            main()
        except SystemExit as stop:
            return int(stop.code or 0)
        return 0

    return run


def _write(path: str, data: Any = CASE) -> None:
    Path(path).parent.mkdir(exist_ok=True)
    Path(path).write_text(json.dumps(data), encoding="utf-8")


def _files() -> list[str]:
    return sorted(str(path) for path in Path().rglob("*") if path.is_file())


def _test_names(path: str) -> list[str]:
    return [test.name for test in TestSuite.from_file_system(path).tests]


class TestApplySuggestions:
    """The --apply-suggestions option."""

    @pytest.mark.parametrize("data", [{"testCases": None}, {"testCases": "x"}])
    def test_a_failure_is_not_a_success(
        self, cli: Any, capsys: pytest.CaptureFixture[str], data: Any
    ) -> None:
        """It used to report an improved file and exit with 0."""
        _write("x.json", data)

        assert cli("x.json", "o.robot", "--apply-suggestions") == 1

        assert _files() == ["x.json"]
        assert capsys.readouterr().out == ""

    def test_errors_reach_the_caller(self) -> None:
        """Data returned unchanged looked like data without anything to improve."""
        with pytest.raises(exceptions.ImportobotError, match="testCases"):
            apply_conversion_suggestions({"testCases": None})

    def test_both_files_are_written(
        self, cli: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The improved data and the suite made from it."""
        _write("x.json")

        assert cli("x.json", "o.robot", "--apply-suggestions") == 0

        assert _files() == ["o.robot", "x.json", "x_improved.json"]
        assert _test_names("o.robot") == ["T"]
        improved = json.loads(Path("x_improved.json").read_text(encoding="utf-8"))
        assert improved == {**CASE, "description": "Description for T"}
        out = capsys.readouterr().out
        assert "Generated improved JSON file: x_improved.json" in out
        assert "Successfully converted improved JSON to o.robot" in out

    def test_the_size_limit_is_for_the_input(
        self, cli: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An indented copy was checked again, and could be over the limit."""
        steps = [{"step": "Log it", "testData": "message: hi"}] * 2000
        _write("x.json", {**CASE, "steps": steps})
        size = Path("x.json").stat().st_size
        monkeypatch.setattr(json_utils, "MAX_JSON_SIZE_MB", (size + 1) / 1024**2)

        assert cli("x.json", "o.robot", "--apply-suggestions") == 0

    def test_the_input_is_not_overwritten(self, cli: Any) -> None:
        """Without this option the same mistake was already refused."""
        _write("x.json")

        assert cli("x.json", "./x.json", "--apply-suggestions") == 1

        assert _files() == ["x.json"]
        assert json.loads(Path("x.json").read_text(encoding="utf-8")) == CASE


@pytest.mark.parametrize(
    "args",
    [
        ["in/*.json", "out"],
        ["in/*.json", "out", "--apply-suggestions"],
        ["in/a.json", "out"],
        ["in/a.json", "out", "--apply-suggestions"],
        ["--files", "in/a.json", "--output", "out"],
        ["--files", "in/a.json", "--output", "out", "--apply-suggestions"],
    ],
    ids=" ".join,
)
def test_one_file_can_be_written_to_a_folder(
    cli: Any, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    """How many files a pattern matches need not be known beforehand."""
    _write("in/a.json")
    Path("out").mkdir()

    assert cli(*args) == 0

    assert _test_names("out/a.robot") == ["T"]
    assert "out/a.robot" in capsys.readouterr().out


@pytest.mark.parametrize(
    "args",
    [["--directory", "in", "--output", "out"], ["in", "out"], ["in/*.json", "out"]],
    ids=" ".join,
)
def test_fetched_data_converts_with_its_folder(cli: Any, args: list[str]) -> None:
    """The file about the download is no test; other files are, whatever their name."""
    Path("out").mkdir()
    _write("in/zephyr-1.json")
    _write("in/zephyr-1.meta.json", {"format": "zephyr", "pages": 1})
    _write("in/lonely.meta.json")

    assert cli(*args) == 0

    assert _files()[3:] == ["out/lonely.meta.robot", "out/zephyr-1.robot"]


def test_a_byte_order_mark_is_not_corruption(cli: Any) -> None:
    """Windows programs put one at the start of UTF-8 files."""
    Path("x.json").write_text("\ufeff" + json.dumps(CASE), encoding="utf-8")

    assert cli("x.json", "o.robot") == 0
    assert _test_names("o.robot") == ["T"]
    text = Path("x.json").read_text(encoding="utf-8")
    assert "\nT\n" in JsonToRobotConverter().convert(text)


def test_input_schema_says_that_it_has_no_effect(
    cli: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """One warning is enough, however many files are given."""
    _write("x.json")
    for name in ("a.md", "b.md"):
        Path(name).write_text("# Fields\n\n## Title\n\nThe name.\n", encoding="utf-8")
    assert cli("x.json", "plain.robot") == 0
    assert capsys.readouterr().err == ""

    args = ["--input-schema", "a.md", "--input-schema", "b.md"]
    try:
        assert cli("x.json", "o.robot", *args) == 0
    finally:
        get_schema_registry().clear()

    warnings = [
        line
        for line in capsys.readouterr().err.splitlines()
        if "--input-schema" in line
    ]
    assert warnings == [
        "Warning: --input-schema does not change the conversion. "
        "The files are read, but nothing uses them yet."
    ]
    assert Path("o.robot").read_bytes() == Path("plain.robot").read_bytes()
