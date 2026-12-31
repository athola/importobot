"""Conversions must never destroy a source file or silently drop an output."""

import json
from pathlib import Path

import pytest

from importobot import exceptions
from importobot.__main__ import main
from importobot.cli.handlers import InputType, detect_input_type
from importobot.core.converter import (
    convert_directory,
    convert_file,
    convert_multiple_files,
)


def _write_case(path: Path, message: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    case = {
        "name": message,
        "steps": [{"step": "Log message", "testData": f"message: {message}"}],
    }
    path.write_text(json.dumps({"testCases": [case]}), encoding="utf-8")
    return path


def test_output_equal_to_input_is_rejected(tmp_path: Path) -> None:
    """Writing the suite over its own source would lose the source."""
    source = _write_case(tmp_path / "case.json", "alpha")
    before = source.read_text(encoding="utf-8")

    with pytest.raises(exceptions.ValidationError, match="same file"):
        convert_file(str(source), str(source))

    assert source.read_text(encoding="utf-8") == before


def test_output_symlinked_to_input_is_rejected(tmp_path: Path) -> None:
    """A different spelling of the same path is just as destructive."""
    source = _write_case(tmp_path / "case.json", "alpha")
    link = tmp_path / "out.robot"
    link.symlink_to(source)

    with pytest.raises(exceptions.ValidationError, match="same file"):
        convert_file(str(source), str(link))


def test_directory_with_clashing_names_writes_nothing(tmp_path: Path) -> None:
    """Both sources are named so the user can rename or split the run."""
    first = _write_case(tmp_path / "in" / "a" / "login.json", "alpha")
    second = _write_case(tmp_path / "in" / "b" / "login.json", "bravo")
    out = tmp_path / "out"

    with pytest.raises(exceptions.ValidationError) as caught:
        convert_directory(str(tmp_path / "in"), str(out))

    assert str(first) in str(caught.value)
    assert str(second) in str(caught.value)
    assert not list(tmp_path.rglob("*.robot"))


def test_file_list_with_clashing_names_is_rejected(tmp_path: Path) -> None:
    """The explicit file list goes through the same check."""
    files = [
        str(_write_case(tmp_path / name / "login.json", name)) for name in ("a", "b")
    ]

    with pytest.raises(exceptions.ValidationError, match=r"login\.robot"):
        convert_multiple_files(files, str(tmp_path / "out"))


def test_same_file_listed_twice_is_converted_once(tmp_path: Path) -> None:
    """Repeating one input loses nothing, so it is not a clash."""
    source = str(_write_case(tmp_path / "login.json", "alpha"))

    convert_multiple_files([source, source], str(tmp_path / "out"))

    assert [p.name for p in (tmp_path / "out").iterdir()] == ["login.robot"]


def test_existing_filename_with_brackets_is_not_a_pattern(tmp_path: Path) -> None:
    """``t[1].json`` as a glob matches ``t1.json``, a different file."""
    wanted = _write_case(tmp_path / "t[1].json", "wanted")
    _write_case(tmp_path / "t1.json", "other")

    assert detect_input_type(str(wanted)) == (InputType.FILE, [str(wanted)])


def test_bracket_pattern_still_expands(tmp_path: Path) -> None:
    """Patterns that name no existing file keep working."""
    match = _write_case(tmp_path / "t1.json", "one")

    assert detect_input_type(str(tmp_path / "t[12].json")) == (
        InputType.WILDCARD,
        [str(match)],
    )


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> None:
    monkeypatch.setattr("sys.argv", ["importobot", "--no-suggestions", *argv])
    main()


def test_output_flag_works_with_a_positional_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The flag used to be ignored, then reported as missing."""
    source, suite = _write_case(tmp_path / "a.json", "alpha"), tmp_path / "a.robot"

    _run(monkeypatch, str(source), "--output", str(suite))

    assert "Log    alpha" in suite.read_text(encoding="utf-8")


def test_conflicting_inputs_are_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """One of the two was silently skipped."""
    first = str(_write_case(tmp_path / "a.json", "alpha"))
    second = str(_write_case(tmp_path / "b.json", "bravo"))

    with pytest.raises(SystemExit):
        _run(monkeypatch, first, "--files", second, "--output", str(tmp_path / "o"))

    assert "only one of INPUT and --files" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()
