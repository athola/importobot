"""Ordinary data passes validation and can be read back."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest

from importobot.medallion.bronze.raw_data_processor import RawDataProcessor
from importobot.medallion.bronze.validation import BronzeValidator
from importobot.medallion.interfaces.data_models import LayerMetadata


@pytest.mark.parametrize(
    ("data", "flagged"),
    [
        ({"test": "café 日本"}, False),
        ({"test": r"C:\users\x41"}, False),
        ({"test": {"steps": ["caf\ufffd"]}}, True),
        ({"caf\ufffd": "test"}, True),
    ],
)
def test_only_damaged_text_is_an_encoding_issue(
    data: dict[str, Any], flagged: bool
) -> None:
    """The replacement character shows that text was decoded wrongly."""
    issues = BronzeValidator().validate_raw_data(data).issues

    assert ("Data may contain encoding issues" in issues) is flagged


def test_keys_that_are_not_text_do_not_stop_validation() -> None:
    """Numbers are unusual keys, but not empty ones."""
    result = BronzeValidator().validate_raw_data({1: "test", 0: "case"})

    assert not any("whitespace-only keys" in issue for issue in result.issues)


def test_processor_returns_the_ingested_records(tmp_path: Path) -> None:
    """The processor reads from the layer it writes to."""
    processor = RawDataProcessor(storage_backend=str(tmp_path))
    metadata = LayerMetadata(
        source_path=Path("a.json"),
        layer_name="bronze",
        ingestion_timestamp=datetime.now(),
    )
    processor.ingest({"tests": [{"name": "A"}]}, metadata)

    assert [r.data for r in processor.get_bronze_records()] == [
        {"tests": [{"name": "A"}]}
    ]


ZEPHYR = {
    "testCase": {"name": "Login", "testCaseKey": "PROJ-T1"},
    "testScript": {"type": "STEP_BY_STEP", "steps": [{"description": "Open"}]},
    "cycle": {"name": "Sprint 1"},
}


@pytest.mark.parametrize("data", [ZEPHYR, {"color": "blue", "size": 5}])
def test_preview_reports_the_measured_confidence(
    data: dict[str, Any], tmp_path: Path
) -> None:
    """The preview shows how sure the detector is, and can be saved as JSON."""
    processor = RawDataProcessor(storage_backend=str(tmp_path))
    detected = processor.detect_format(data)
    confidence = processor.get_format_confidence(data, detected)
    assert confidence < 1.0

    preview = json.loads(json.dumps(processor.preview_ingestion_dict(data)))
    assert preview["detected_format"] == detected.value
    assert preview["format_confidence"] == {detected.value: confidence}

    record = processor.ingest_with_detection(data, {})
    assert record.format_detection.confidence_score == confidence


def test_every_validation_method_gives_the_same_answer(tmp_path: Path) -> None:
    """Both names of the layer validation use the same rules."""
    processor = RawDataProcessor(storage_backend=str(tmp_path))
    inputs: tuple[Any, ...] = ({"tests": []}, "{not json")
    for data in inputs:
        first, second = processor.validate(data), processor.validate_layer_data(data)
        assert (first.is_valid, first.severity, first.issues) == (
            second.is_valid,
            second.severity,
            second.issues,
        )


@pytest.mark.parametrize(("required", "refused"), [(0.5, False), (0.95, True)])
def test_only_refused_data_has_errors(
    required: float, refused: bool, tmp_path: Path
) -> None:
    """Remarks about data that was accepted are warnings, not errors."""
    data = {"name": "Login", "steps": ""}
    processor = RawDataProcessor(
        storage_backend=str(tmp_path), quality_thresholds={"min_valid": required}
    )
    issues = processor.validate_before_ingestion(data).issues
    assert "High percentage of null/empty values (33.3%)" in issues

    record = processor.ingest_with_detection(data, {})
    result = cast(dict[str, Any], record)["processing_result"]
    assert result.errors == (issues if refused else [])
    if not refused:
        assert result.warnings == issues
