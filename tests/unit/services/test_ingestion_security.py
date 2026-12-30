"""The security gateway keeps refused input out of the Bronze layer."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from importobot.medallion.interfaces.enums import ProcessingStatus
from importobot.services.data_ingestion_service import (
    DataIngestionService,
    FileContentCache,
)

SCRIPT = {"name": "<script>alert(1)</script>"}


@pytest.fixture(name="bronze")
def bronze_fixture() -> MagicMock:
    """Return a Bronze layer that records what reaches it."""
    return MagicMock()


@pytest.fixture(name="service")
def service_fixture(bronze: MagicMock) -> DataIngestionService:
    """Return an ingestion service whose security gateway is on."""
    return DataIngestionService(bronze_layer=bronze, enable_security_gateway=True)


class TestRefusedInput:
    """Refused input is a failure with a reason and is never stored."""

    @pytest.mark.parametrize("source", ["file", "string", "dictionary"])
    def test_every_way_in_is_checked(
        self,
        service: DataIngestionService,
        bronze: MagicMock,
        tmp_path: Path,
        source: str,
    ) -> None:
        """A script is refused whether it is a file, a string or a dictionary.

        GIVEN test data that holds a script
        WHEN it is ingested in any of the three ways
        THEN the result has failed, gives the reason and nothing is stored
        """
        text = json.dumps(SCRIPT)
        if source == "file":
            path = tmp_path / "case.json"
            path.write_text(text, encoding="utf-8")
            result = service.ingest_file(path)
        elif source == "string":
            result = service.ingest_json_string(text)
        else:
            result = service.ingest_data_dict(dict(SCRIPT))

        assert result.status is ProcessingStatus.FAILED
        assert "security validation failed" in result.errors[0]
        bronze.ingest.assert_not_called()

    def test_a_refused_path_is_not_read(
        self, service: DataIngestionService, bronze: MagicMock
    ) -> None:
        """The path is checked before the file is opened.

        GIVEN a path to a file of the operating system
        WHEN it is ingested
        THEN the path is the reason for the failure and nothing is stored
        """
        result = service.ingest_file("/etc/passwd")

        assert result.status is ProcessingStatus.FAILED
        assert "File path security validation failed" in result.errors[0]
        bronze.ingest.assert_not_called()

    @pytest.mark.parametrize("source", ["string", "dictionary"])
    def test_a_gateway_without_an_answer_stores_nothing(
        self, service: DataIngestionService, bronze: MagicMock, source: str
    ) -> None:
        """Input is not used unchecked when the gateway returns no data.

        GIVEN a gateway that calls the input safe but does not return it
        WHEN the input is ingested
        THEN the result has failed and nothing is stored
        """
        gateway = MagicMock()
        gateway.sanitize_api_input.return_value = {"is_safe": True}
        service._security_gateway = gateway

        if source == "string":
            result = service.ingest_json_string('{"name": "x"}')
        else:
            result = service.ingest_data_dict({"name": "x"})

        assert result.status is ProcessingStatus.FAILED
        assert "Sanitized data missing" in result.errors[0]
        bronze.ingest.assert_not_called()


class TestFileContentCache:
    """The cache never returns text that the file no longer holds."""

    @staticmethod
    def cached(tmp_path: Path, **options: Any) -> tuple[FileContentCache, Path]:
        """Return a cache that holds one file, and the path of the file."""
        path = tmp_path / "case.json"
        path.write_text("old", encoding="utf-8")
        cache = FileContentCache(**options)
        cache.cache_content(path, "old")
        assert cache.get_cached_content(path) == "old"
        return cache, path

    def test_a_deleted_file_is_forgotten(self, tmp_path: Path) -> None:
        """A file that is gone has no content.

        GIVEN a cached file
        WHEN the file is deleted
        THEN the cache has no content for it
        """
        cache, path = self.cached(tmp_path)
        path.unlink()

        assert cache.get_cached_content(path) is None

    def test_a_changed_file_is_read_again(self, tmp_path: Path) -> None:
        """A newer file replaces the cached content.

        GIVEN a cached file
        WHEN the file changes
        THEN the cache has no content for it
        """
        cache, path = self.cached(tmp_path)
        path.write_text("new", encoding="utf-8")
        os.utime(path, (1, 1))

        assert cache.get_cached_content(path) is None

    @pytest.mark.parametrize("reason", ["absent", "deleted", "changed", "expired"])
    def test_every_unsuccessful_lookup_is_a_miss(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str
    ) -> None:
        """The reported hit rate counts each lookup once.

        GIVEN a cache with one hit so far
        WHEN a lookup finds nothing that can be used, for any reason
        THEN one hit and one miss are reported
        """
        telemetry = MagicMock()
        cache, path = self.cached(tmp_path, ttl_seconds=60, telemetry_client=telemetry)
        if reason == "absent":
            path = tmp_path / "other.json"
        elif reason == "deleted":
            path.unlink()
        elif reason == "changed":
            os.utime(path, (1, 1))
        else:
            later = time.time() + 61
            monkeypatch.setattr(time, "time", lambda: later)

        cache.get_cached_content(path)

        reported = telemetry.record_cache_metrics.call_args
        assert (reported.kwargs["hits"], reported.kwargs["misses"]) == (1, 1)
