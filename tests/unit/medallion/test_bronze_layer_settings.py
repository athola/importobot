"""How the bronze layer reads the lifetime of records in memory."""

from __future__ import annotations

from pathlib import Path

import pytest

from importobot.medallion.bronze_layer import BronzeLayer


@pytest.mark.parametrize("seconds", [None, 0, 60])
def test_a_valid_lifetime_gives_no_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, seconds: int | None
) -> None:
    """Zero, the default, keeps records without a time limit."""
    layer = BronzeLayer(storage_path=tmp_path, in_memory_ttl_seconds=seconds)

    assert layer._in_memory_ttl_seconds == (seconds or None)
    assert "in_memory_ttl_seconds" not in caplog.text


def test_a_negative_lifetime_gives_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The default is used instead."""
    layer = BronzeLayer(storage_path=tmp_path, in_memory_ttl_seconds=-1)

    assert layer._in_memory_ttl_seconds is None
    assert "in_memory_ttl_seconds -1 must be >= 0" in caplog.text
