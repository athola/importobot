"""Ordinary data passes validation and can be read back."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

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
