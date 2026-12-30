"""Severity says how serious a problem is, as everywhere else."""

from typing import Any, cast

import pytest

from importobot.services.quality_assessment_service import QualityAssessmentService
from importobot.utils.validation_models import QualitySeverity

GOOD = {"name": "Login", "steps": ["open"]}


@pytest.mark.parametrize(
    ("data", "severity"),
    [
        (GOOD, QualitySeverity.INFO),
        ({"name": "Login", "steps": ""}, QualitySeverity.MEDIUM),
        ({"name": "Login", "a": "", "b": "", "c": ""}, QualitySeverity.HIGH),
    ],
)
def test_worse_data_has_a_higher_severity(
    data: dict[str, Any], severity: QualitySeverity
) -> None:
    """Good data needs no attention, poor data does."""
    result = QualityAssessmentService(
        high_threshold=0.9, medium_threshold=0.75
    ).validate_before_ingestion(data)
    assert result.is_valid is True
    assert result.severity is severity


def test_invalid_data_is_critical_and_says_why() -> None:
    """The reasons found by the validator are kept."""
    data = cast(dict[str, Any], ["not a dictionary"])
    service = QualityAssessmentService()
    reasons = service.validator.validate_raw_data(data).issues
    assert reasons

    result = service.validate_before_ingestion(data)
    assert result.is_valid is False
    assert result.severity is QualitySeverity.CRITICAL
    assert result.issues[: len(reasons)] == reasons


def test_data_below_the_required_quality_says_why() -> None:
    """A failure that comes from the score alone has a reason too."""
    service = QualityAssessmentService(
        high_threshold=0.5, medium_threshold=0.4, min_quality_for_valid=0.95
    )
    result = service.validate_before_ingestion({"name": "Login", "steps": ""})
    assert result.is_valid is False
    assert result.severity is QualitySeverity.CRITICAL
    assert result.issues[-1] == "Quality score 0.80 is below the required 0.95"


def test_warnings_are_counted() -> None:
    """Quality warnings reach the result."""
    result = QualityAssessmentService(
        high_threshold=0.9, medium_threshold=0.75
    ).validate_before_ingestion({"name": "Login", "steps": ""})
    assert result.warning_count == 3
    assert result.issues == [
        "High percentage of null/empty values (33.3%)",
        "Low completeness: 0.50",
        "Data quality is moderate (score: 0.80)",
    ]
