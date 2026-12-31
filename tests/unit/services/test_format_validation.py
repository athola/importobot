"""The format strategy of the validation service."""

from __future__ import annotations

from typing import Any

import pytest

from importobot.services.strategies import FormatValidationStrategy
from importobot.utils.validation_models import ValidationSeverity


@pytest.mark.parametrize(
    ("data", "severity", "message"),
    [
        ({"tests": [{"name": "A"}]}, ValidationSeverity.INFO, None),
        ({"name": "A"}, ValidationSeverity.WARNING, "lacks complex structure"),
        ({}, ValidationSeverity.ERROR, "Format data"),
        (["not", "a", "dict"], ValidationSeverity.ERROR, "Format data"),
    ],
    ids=["structured", "flat", "empty", "wrong-type"],
)
def test_severity_matches_the_data(
    data: Any, severity: ValidationSeverity, message: str | None
) -> None:
    """Only data that could be a test export passes without a remark."""
    result = FormatValidationStrategy().validate(data, {})

    assert result.severity == severity
    if message is None:
        assert not result.messages
    else:
        assert message in result.messages[0]
