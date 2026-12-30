"""Stored records survive failures, and queries see everything stored."""

from __future__ import annotations

import json
import os
import shutil
import threading
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

import pytest

from importobot.medallion.bronze_layer import BronzeLayer
from importobot.medallion.interfaces.data_models import LayerMetadata, LayerQuery
from importobot.medallion.interfaces.enums import ProcessingStatus
from importobot.medallion.storage import local
from importobot.medallion.storage.local import (
    LocalStorageBackend,
    _exclusive_file_lock,
)


def _metadata(**overrides: Any) -> LayerMetadata:
    options: dict[str, Any] = {
        "source_path": Path("case.json"),
        "layer_name": "bronze",
        "ingestion_timestamp": datetime.now(),
    }
    return LayerMetadata(**{**options, **overrides})


@pytest.fixture(name="backend")
def _backend(tmp_path: Path) -> LocalStorageBackend:
    return LocalStorageBackend({"base_path": str(tmp_path / "store")})


def _store(backend: LocalStorageBackend, *names: str, **metadata: Any) -> None:
    for name in names:
        assert backend.store_data("bronze", name, {"id": name}, _metadata(**metadata))


def _snapshot(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): path.read_text(encoding="utf-8")
        for path in sorted(folder.rglob("*.json"))
    }


class TestPaths:
    """Identifiers never select a file outside the layer."""

    @pytest.mark.parametrize("name", ["../../../victim", "/abs", "..", "", "a\\b"])
    def test_unsafe_identifiers_are_refused(
        self, backend: LocalStorageBackend, tmp_path: Path, name: str
    ) -> None:
        """Neither part of the address may walk the file system."""
        victim = tmp_path / "victim.json"
        victim.write_text("{}", encoding="utf-8")

        for layer, record in (("bronze", name), (name, "record")):
            assert backend.store_data(layer, record, {"x": 1}, _metadata()) is False
            assert backend.retrieve_data(layer, record) is None
            assert backend.delete_data(layer, record) is False
        assert backend.list_data_ids("../store/bronze") == []
        assert victim.read_text(encoding="utf-8") == "{}"


class TestWrites:
    """A failed write leaves the previous record alone."""

    def test_unserializable_metadata_keeps_the_old_record(
        self, backend: LocalStorageBackend
    ) -> None:
        """The data file used to be replaced before the metadata failed."""
        _store(backend, "a")
        broken = _metadata(custom_metadata={"bad": object()})

        assert backend.store_data("bronze", "a", {"id": "new"}, broken) is False

        stored = backend.retrieve_data("bronze", "a")
        assert stored is not None
        assert stored[0] == {"id": "a"}

    def test_no_temporary_files_remain(self, backend: LocalStorageBackend) -> None:
        """Scratch files would be counted as records."""
        _store(backend, "a", "a", "b")

        files = [p.name for p in backend.base_path.rglob("*") if p.is_file()]
        assert sorted(files) == ["a.json", "a.json", "b.json", "b.json"]

    def test_lock_excludes_late_arrivals(self, tmp_path: Path) -> None:
        """A waiter on a deleted lock file must not share with a newcomer."""
        lock, active, worst = tmp_path / "x.lock", 0, 0
        guard = threading.Lock()

        def work() -> None:
            nonlocal active, worst
            for _ in range(150):
                with _exclusive_file_lock(lock):
                    with guard:
                        active += 1
                        worst = max(worst, active)
                    with guard:
                        active -= 1

        threads = [threading.Thread(target=work) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert worst == 1

    def test_rejected_write_is_reported(
        self, backend: LocalStorageBackend, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The backend signals failure by returning False."""
        monkeypatch.setattr(backend, "store_data", lambda *_args: False)
        layer = BronzeLayer(storage_backend=backend)

        result = layer.ingest({"testCase": {"name": "a"}}, _metadata())

        assert result.status is ProcessingStatus.FAILED
        assert result.errors


class TestBackups:
    """Backups match the layer, and restoring is all or nothing."""

    def test_unrelated_folder_is_not_restored(
        self, backend: LocalStorageBackend, tmp_path: Path
    ) -> None:
        """An empty folder used to wipe the layer and report success."""
        _store(backend, "a")
        (tmp_path / "empty").mkdir()

        assert backend.restore_layer("bronze", tmp_path / "empty") is False
        assert backend.list_data_ids("bronze") == ["a"]

    def test_failed_restore_keeps_the_layer(
        self,
        backend: LocalStorageBackend,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A copy that dies halfway leaves a partial folder behind."""
        _store(backend, "a")
        backup = tmp_path / "backup"
        assert backend.backup_layer("bronze", backup)
        before = _snapshot(backend.base_path / "bronze")

        def partial(_source: Path, target: Path, **_options: Any) -> None:
            Path(target).mkdir(parents=True)
            raise OSError("disk full")

        monkeypatch.setattr(shutil, "copytree", partial)

        assert backend.restore_layer("bronze", backup) is False
        assert _snapshot(backend.base_path / "bronze") == before

    def test_backup_drops_records_deleted_since_the_last_one(
        self, backend: LocalStorageBackend, tmp_path: Path
    ) -> None:
        """Otherwise restoring brings deleted data back."""
        backup = tmp_path / "backup"
        _store(backend, "a", "b")
        assert backend.backup_layer("bronze", backup)
        backend.delete_data("bronze", "a")

        assert backend.backup_layer("bronze", backup)

        assert list(_snapshot(backup)) == ["data/b.json", "metadata/b.json"]

    def test_backup_refuses_to_replace_other_files(
        self, backend: LocalStorageBackend, tmp_path: Path
    ) -> None:
        """A mistyped path must not cost the user a folder."""
        _store(backend, "a")
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs" / "note.txt").write_text("keep", encoding="utf-8")

        assert backend.backup_layer("bronze", tmp_path / "docs") is False
        assert (tmp_path / "docs" / "note.txt").exists()


class TestQueries:
    """Filters apply, and time zones do not break comparisons."""

    def test_records_from_another_writer_are_seen(
        self, backend: LocalStorageBackend
    ) -> None:
        """Two backends on one folder used to miss each other's records."""
        other = LocalStorageBackend({"base_path": str(backend.base_path)})
        _store(backend, "a")
        backend.query_data("bronze", LayerQuery("bronze"))
        _store(other, "b")
        _store(backend, "c")

        found = backend.query_data("bronze", LayerQuery("bronze"))

        assert sorted(record["id"] for record in found.records) == ["a", "b", "c"]

    def test_mixed_time_zones(self, backend: LocalStorageBackend) -> None:
        """Naive times are local, so both kinds are comparable."""
        now = datetime.now()
        old = datetime.now(timezone.utc) - timedelta(days=30)
        _store(backend, "naive", ingestion_timestamp=now)
        _store(backend, "aware", ingestion_timestamp=old)
        window = (old - timedelta(days=1), old + timedelta(days=1))

        found = backend.query_data("bronze", LayerQuery("bronze", date_range=window))

        assert [record["id"] for record in found.records] == ["aware"]
        assert backend.cleanup_old_data("bronze", 7) == 1
        assert backend.list_data_ids("bronze") == ["naive"]

    def test_field_filters_apply(self, backend: LocalStorageBackend) -> None:
        """Filters were ignored, as was a filter on a missing field."""
        _store(backend, "a", "b")

        def ids(filters: dict[str, Any], limit: int | None = None) -> list[str]:
            query = LayerQuery("bronze", filters=filters, limit=limit)
            return [r["id"] for r in backend.query_data("bronze", query).records]

        assert ids({"id": "a"}) == ["a"]
        assert ids({"id": "a"}, limit=1) == ["a"]
        assert ids({"missing": 1}) == []

    @pytest.mark.parametrize("damaged", ["data", "metadata"])
    @pytest.mark.parametrize("filters", [{}, {"kind": "case"}])
    def test_one_damaged_record_does_not_hide_the_others(
        self,
        backend: LocalStorageBackend,
        caplog: pytest.LogCaptureFixture,
        damaged: str,
        filters: dict[str, Any],
    ) -> None:
        """The query used to come back empty."""
        for name in ("a", "b", "c"):
            data = {"id": name, "kind": "case"}
            assert backend.store_data("bronze", name, data, _metadata())
        path = backend.base_path / "bronze" / damaged / "b.json"
        path.write_text('{"id": "b"', encoding="utf-8")

        found = backend.query_data("bronze", LayerQuery("bronze", filters=filters))

        assert sorted(record["id"] for record in found.records) == ["a", "c"]
        assert (found.total_count, found.retrieved_count) == (2, 2)
        assert "b.json" in caplog.text

    def test_newest_records_come_first(self, backend: LocalStorageBackend) -> None:
        """Pages follow the time of writing, and the count covers all pages."""
        _store(backend, "b", "d", "a", "c")
        for age, name in enumerate("abcd"):
            path = backend.base_path / "bronze" / "metadata" / f"{name}.json"
            os.utime(path, (1_000_000 - age, 1_000_000 - age))

        def page(**options: Any) -> tuple[list[str], int]:
            found = backend.query_data("bronze", LayerQuery("bronze", **options))
            return [record["id"] for record in found.records], found.total_count

        assert page() == (["a", "b", "c", "d"], 4)
        assert page(limit=2) == (["a", "b"], 4)
        assert page(limit=2, offset=1) == (["b", "c"], 4)
        assert page(limit=2, offset=3) == (["d"], 4)
        assert page(data_ids=["d", "b"], limit=1) == (["b"], 2)


def test_retention_deletes_only_what_is_older(
    backend: LocalStorageBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A record as old as the retention period is still kept."""
    now = datetime(2024, 3, 10, 12)

    class Clock(datetime):
        """A clock that stands still."""

        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Clock:
            """Return the same moment every time."""
            return cls(2024, 3, 10, 12, tzinfo=tz)

    monkeypatch.setattr(local, "datetime", Clock)
    limit = now - timedelta(days=7)
    _store(backend, "older", ingestion_timestamp=limit - timedelta(seconds=1))
    _store(backend, "limit", ingestion_timestamp=limit)
    _store(backend, "newer", ingestion_timestamp=now)

    assert backend.cleanup_old_data("bronze", 7) == 1
    assert sorted(backend.list_data_ids("bronze")) == ["limit", "newer"]
    assert not (backend.base_path / "bronze" / "metadata" / "older.json").exists()
    assert backend.cleanup_old_data("bronze", 7) == 0


class TestBronzeRecords:
    """The layer combines what is in memory with what is on disk."""

    def _ingest(self, layer: BronzeLayer, *names: str) -> None:
        for name in names:
            layer.ingest({"testCase": {"name": name}, "owner": name}, _metadata())

    def _owners(self, layer: BronzeLayer, **options: Any) -> list[str]:
        return sorted(r.data["owner"] for r in layer.get_bronze_records(**options))

    def test_evicted_records_are_still_found(
        self, backend: LocalStorageBackend
    ) -> None:
        """Any record in memory used to hide all of those on disk."""
        layer = BronzeLayer(storage_backend=backend, max_in_memory_records=1)
        self._ingest(layer, "a", "b", "c")

        assert self._owners(layer) == ["a", "b", "c"]
        assert len(self._owners(layer, limit=2)) == 2

    def test_filter_applies_before_the_limit(
        self, backend: LocalStorageBackend
    ) -> None:
        """Otherwise only the newest records are searched."""
        self._ingest(BronzeLayer(storage_backend=backend), "a", "b", "c")
        layer = BronzeLayer(storage_backend=backend)

        assert self._owners(layer, filter_criteria={"owner": "a"}, limit=1) == ["a"]

    def test_time_filters(self, backend: LocalStorageBackend) -> None:
        """Offsets are accepted and nonsense is not."""
        layer = BronzeLayer(storage_backend=backend)
        self._ingest(layer, "a")
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

        after = {"ingestion_timestamp_after": past}
        before = {"ingestion_timestamp_before": past}
        assert self._owners(layer, filter_criteria=after) == ["a"]
        assert self._owners(layer, filter_criteria=before) == []
        with pytest.raises(ValueError, match="yesterday"):
            layer.get_bronze_records({"ingestion_timestamp_after": "yesterday"})


def test_stored_files_are_plain_json(backend: LocalStorageBackend) -> None:
    """The on-disk format is unchanged by the atomic write."""
    _store(backend, "a")

    data_file = backend.base_path / "bronze" / "data" / "a.json"
    assert json.loads(data_file.read_text(encoding="utf-8")) == {"id": "a"}


def test_records_in_memory_are_not_read_again(
    backend: LocalStorageBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the stored records missing from memory are loaded from disk."""
    BronzeLayer(storage_backend=backend).ingest({"id": "old"}, _metadata())
    layer = BronzeLayer(storage_backend=backend)
    layer.ingest({"id": "new"}, _metadata())

    loaded: list[str] = []
    load = backend._load_data_file

    def record_load(layer_path: Path, data_id: str) -> dict[str, Any] | None:
        loaded.append(data_id)
        return load(layer_path, data_id)

    monkeypatch.setattr(backend, "_load_data_file", record_load)
    records = layer.get_bronze_records(filter_criteria={"layer_name": "bronze"})

    assert {record.data["id"] for record in records} == {"old", "new"}
    assert len(loaded) == 1
