"""The file strategy checks every way to write a path."""

import os
from pathlib import Path
from typing import Any

import pytest

from importobot.services.strategies.file_validation import FileValidationStrategy
from importobot.utils.validation_models import ValidationSeverity


@pytest.mark.parametrize("convert", [str, Path, os.fsencode])
def test_every_kind_of_path_is_checked(convert: Any) -> None:
    """A dangerous path is found however it is written."""
    result = FileValidationStrategy().validate(convert("/etc/passwd"), {})
    assert result.is_valid is False
    assert result.severity is ValidationSeverity.ERROR
    assert result.messages == (
        FileValidationStrategy().validate("/etc/passwd", {}).messages
    )


@pytest.mark.parametrize("convert", [str, Path, os.fsencode])
def test_ordinary_paths_are_accepted(convert: Any, tmp_path: Path) -> None:
    """A normal file passes in all three forms."""
    result = FileValidationStrategy().validate(
        convert(str(tmp_path / "export.json")), {}
    )
    assert result.is_valid is True
    assert result.messages == []


@pytest.mark.parametrize("value", [None, 5, ["/etc/passwd"], {"path": "x"}])
def test_other_types_are_refused(value: Any) -> None:
    """Something that is not a path cannot be called safe."""
    result = FileValidationStrategy().validate(value, {})
    assert result.is_valid is False
    assert result.severity is ValidationSeverity.ERROR
    assert result.messages == [
        f"A file path must be text or a path, not {type(value).__name__}"
    ]
