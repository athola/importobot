"""What the bronze layer keeps in memory, and for how long."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from importobot.medallion import bronze_layer
from importobot.medallion.bronze_layer import BronzeLayer
from importobot.medallion.interfaces.data_models import LayerMetadata
from importobot.medallion.interfaces.enums import ProcessingStatus
from importobot.medallion.storage.local import LocalStorageBackend

START = datetime(2024, 1, 1, 12)


def _metadata(**overrides: Any) -> LayerMetadata:
    options: dict[str, Any] = {
        "source_path": Path("case.json"),
        "layer_name": "bronze",
        "ingestion_timestamp": START,
    }
    return LayerMetadata(**{**options, **overrides})


def _names(layer: BronzeLayer, **filters: Any) -> list[str]:
    return [record.data["name"] for record in layer.get_bronze_records(filters)]


def test_rejected_data_leaves_the_layer_readable(tmp_path: Path) -> None:
    """A list used to be stored first and then made every later read fail."""
    backend = LocalStorageBackend({"base_path": str(tmp_path)})
    layer = BronzeLayer(storage_backend=backend)
    layer.ingest({"name": "good test"}, _metadata())

    result = layer.ingest([{"name": "bad test"}], _metadata())

    assert result.status is ProcessingStatus.FAILED
    assert (result.success_count, result.error_count) == (0, 1)
    assert result.errors == ["Data must be a dictionary structure"]
    assert _names(layer) == ["good test"]
    assert _names(layer, name="good test") == ["good test"]
    assert len(backend.list_data_ids("bronze")) == 1


def test_later_changes_do_not_reach_the_stored_record() -> None:
    """Records are described as immutable, but the caller still held the data."""
    layer = BronzeLayer()
    data: dict[str, Any] = {"name": "test", "steps": [{"action": "click"}]}
    metadata = _metadata(custom_metadata={"tags": ["a"]})
    layer.ingest(data, metadata)

    data["name"] = "changed"
    data["steps"][0]["action"] = "changed"
    metadata.custom_metadata["tags"].append("b")

    assert _names(layer, name="test") == ["test"]
    record = layer.get_bronze_records()[0]
    assert record.data == {"name": "test", "steps": [{"action": "click"}]}
    assert record.metadata.custom_attributes == {"tags": ["a"]}


def test_metadata_object_can_be_reused_for_the_next_record() -> None:
    """The second ingest used to rewrite the metadata of the first record."""
    layer = BronzeLayer()
    metadata = _metadata()
    first = layer.ingest({"name": "test 1"}, metadata)
    first_hash = first.metadata.data_hash
    metadata.source_path = Path("other.json")
    layer.ingest({"name": "test 2"}, metadata)

    records = layer.get_bronze_records({"name": "test 1"})

    assert [r.metadata.source_checksum for r in records] == [first_hash]
    assert _names(layer, source_path="case.json") == ["test 1"]
    assert _names(layer, source_path="other.json") == ["test 2"]


def test_oldest_records_leave_when_the_layer_is_full() -> None:
    """The limit counts records, and ingesting one again makes it the newest."""
    layer = BronzeLayer(max_in_memory_records=2)
    for name in ("test 1", "test 2", "test 1", "test 3"):
        layer.ingest({"name": name}, _metadata())

    assert _names(layer) == ["test 1", "test 3"]
    assert len(layer._ingestion_order) == 2


def test_records_expire_after_their_lifetime(monkeypatch: pytest.MonkeyPatch) -> None:
    """A record is dropped by the first ingest after its lifetime has passed."""

    class Clock(datetime):
        """A clock the test moves by hand."""

        current = START

        @classmethod
        def now(cls, tz: Any = None) -> Any:
            """Return the time the test chose."""
            return cls.current

    monkeypatch.setattr(bronze_layer, "datetime", Clock)
    layer = BronzeLayer(in_memory_ttl_seconds=60)
    layer.ingest({"name": "test 1"}, _metadata())
    Clock.current = START + timedelta(seconds=30)
    layer.ingest({"name": "test 2"}, _metadata())
    Clock.current = START + timedelta(seconds=60)
    layer.ingest({"name": "test 3"}, _metadata())
    assert _names(layer) == ["test 1", "test 2", "test 3"]

    Clock.current = START + timedelta(seconds=61)
    layer.ingest({"name": "test 4"}, _metadata())

    assert _names(layer) == ["test 2", "test 3", "test 4"]


def test_unknown_filter_matches_nothing() -> None:
    """A misspelled filter must not return every record."""
    layer = BronzeLayer()
    layer.ingest({"name": "test 1", "info": {"owner": "me"}}, _metadata())

    assert _names(layer, **{"info.owner": "me"}) == ["test 1"]
    assert _names(layer, nmae="test 1") == []
    assert _names(layer, name="test 1", nmae="test 1") == []
