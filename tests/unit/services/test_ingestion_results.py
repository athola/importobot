"""What the ingestion service hands to the Bronze layer and returns."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from importobot.medallion.interfaces.enums import ProcessingStatus, SupportedFormat
from importobot.services.data_ingestion_service import DataIngestionService
from importobot.services.security_types import SecurityLevel

DATA = {"name": "Login", "steps": [{"step": "Open the page"}]}
TEXT = json.dumps(DATA)
Ingest = Callable[[DataIngestionService, Path], Any]

WAYS_IN: dict[str, Ingest] = {
    "file": lambda service, path: service.ingest_file(path),
    "string": lambda service, _: service.ingest_json_string(TEXT, "login"),
    "dictionary": lambda service, _: service.ingest_data_dict(dict(DATA), "login"),
}


@pytest.fixture(name="bronze")
def bronze_fixture() -> MagicMock:
    """Return a Bronze layer that accepts everything."""
    bronze = MagicMock()
    bronze.ingest.return_value.details = {}
    return bronze


@pytest.fixture(name="path")
def path_fixture(tmp_path: Path) -> Path:
    """Return a file with the test data."""
    path = tmp_path / "login.json"
    path.write_text(TEXT, encoding="utf-8")
    return path


class TestAcceptedInput:
    """Every way in delivers the same data with a full description of it."""

    @pytest.mark.parametrize("way", WAYS_IN)
    def test_data_and_metadata_reach_the_layer(
        self, bronze: MagicMock, path: Path, way: str
    ) -> None:
        """The layer gets the data, its hash, its size and its format.

        GIVEN a service with a format detector and without a gateway
        WHEN valid data is ingested
        THEN the metadata describes it and says nothing about security
        """
        detector = MagicMock()
        detector.detect_format.return_value = SupportedFormat.ZEPHYR
        service = DataIngestionService(bronze, format_service=detector)

        result = WAYS_IN[way](service, path)

        assert result is bronze.ingest.return_value
        assert result.details == {}
        data, metadata = bronze.ingest.call_args.args
        assert data == DATA
        detector.detect_format.assert_called_once_with(DATA)
        compact = json.dumps(DATA, sort_keys=True, separators=(",", ":"))
        assert metadata.data_hash == hashlib.blake2b(compact.encode()).hexdigest()
        assert metadata.format_type is SupportedFormat.ZEPHYR
        assert (metadata.layer_name, metadata.record_count) == ("bronze", 2)
        assert metadata.file_size_bytes == (len(TEXT) if way == "file" else 0)
        assert isinstance(metadata.ingestion_timestamp, datetime)
        assert metadata.custom_metadata == {}
        assert (
            metadata.source_path
            == {
                "file": path,
                "string": Path("string_input/login"),
                "dictionary": Path("dict_input/login"),
            }[way]
        )

    @pytest.mark.parametrize("way", WAYS_IN)
    def test_the_security_check_is_on_record(
        self, bronze: MagicMock, path: Path, way: str
    ) -> None:
        """The outcome of the check is stored, without a copy of the data.

        GIVEN a service with the security gateway on
        WHEN valid data is ingested
        THEN record and result share one identifier and name the level
        """
        service = DataIngestionService(
            bronze, security_level="strict", enable_security_gateway=True
        )

        result = WAYS_IN[way](service, path)

        data, metadata = bronze.ingest.call_args.args
        stored = metadata.custom_metadata
        returned = result.details["security_info"]
        assert data == DATA
        assert stored["security_validation"]["is_safe"] is True
        assert "sanitized_data" not in stored["security_validation"]
        assert stored["security_level"] == returned["security_level"] == "strict"
        assert stored["correlation_id"] == returned["correlation_id"]
        assert len(returned["correlation_id"]) == 36
        checks = {
            "file": {"file_validation", "json_validation"},
            "string": {"json_validation"},
            "dictionary": {"dict_validation"},
        }[way]
        assert set(returned) == checks | {"security_level", "correlation_id"}
        assert all(returned[check]["is_safe"] for check in checks)

    @pytest.mark.parametrize("way", WAYS_IN)
    def test_the_gateway_learns_the_source(
        self, bronze: MagicMock, path: Path, way: str
    ) -> None:
        """The gateway can log which input it checked.

        GIVEN a gateway that accepts everything
        WHEN data is ingested
        THEN the gateway gets the input as JSON, with its source and identifier
        """
        gateway = MagicMock()
        gateway.validate_file_operation.return_value = {"is_safe": True}
        gateway.sanitize_api_input.return_value = {
            "is_safe": True,
            "sanitized_data": {"name": "cleaned"},
        }
        service = DataIngestionService(bronze, enable_security_gateway=True)
        service._security_gateway = gateway

        result = WAYS_IN[way](service, path)

        identifier = result.details["security_info"]["correlation_id"]
        gateway.sanitize_api_input.assert_called_once_with(
            DATA if way == "dictionary" else TEXT,
            input_type="json",
            context={
                "source": str(path) if way == "file" else "login",
                "correlation_id": identifier,
            },
        )
        assert bronze.ingest.call_args.args[0] == {"name": "cleaned"}
        if way == "file":
            gateway.validate_file_operation.assert_called_once_with(
                path, "read", correlation_id=identifier
            )

    def test_a_failing_detector_leaves_the_format_open(self, bronze: MagicMock) -> None:
        """Data of an unknown format is still stored.

        GIVEN a format detector that raises an error
        WHEN data is ingested
        THEN it reaches the layer with the format UNKNOWN
        """
        detector = MagicMock()
        detector.detect_format.side_effect = RuntimeError("no idea")
        service = DataIngestionService(bronze, format_service=detector)

        service.ingest_data_dict(dict(DATA))

        metadata = bronze.ingest.call_args.args[1]
        assert metadata.format_type is SupportedFormat.UNKNOWN


class TestFailedInput:
    """A failure is one complete result, never an exception."""

    @pytest.mark.parametrize(
        ("ingest", "message", "source"),
        [
            (lambda s, d: s.ingest_file(d / "no.json"), "File not found: ", "no.json"),
            (
                lambda s, d: s.ingest_file(d / "bad.json"),
                "Invalid JSON in file ",
                "bad.json",
            ),
            (
                lambda s, _: s.ingest_json_string("{bad", "text"),
                "Invalid JSON string 'text': ",
                "text",
            ),
            (
                lambda s, _: s.ingest_json_string("7", "seven"),
                "Failed to ingest JSON string 'seven': ",
                "seven",
            ),
        ],
    )
    def test_the_result_says_what_failed(
        self,
        bronze: MagicMock,
        tmp_path: Path,
        ingest: Ingest,
        message: str,
        source: str,
    ) -> None:
        """Counts, message, source and times all describe the failure.

        GIVEN input that is missing or is not a JSON object
        WHEN it is ingested without a gateway
        THEN the result counts one error, gives the reason and nothing is stored
        """
        (tmp_path / "bad.json").write_text("{bad", encoding="utf-8")

        result = ingest(DataIngestionService(bronze), tmp_path)

        bronze.ingest.assert_not_called()
        assert result.status is ProcessingStatus.FAILED
        assert len(result.errors) == 1
        assert result.errors[0].startswith(message)
        assert (result.error_count, result.processed_count) == (1, 0)
        assert (result.success_count, result.warning_count) == (0, 0)
        assert result.skipped_count == 0
        assert result.quality_metrics.quality_issues == result.errors
        assert result.quality_metrics.overall_score == 0.0
        assert result.quality_metrics.validation_errors == 1
        assert result.metadata.source_path.name == source
        assert result.metadata.layer_name == "bronze"
        assert result.metadata.ingestion_timestamp == result.start_timestamp
        assert result.start_timestamp <= result.metadata.processing_timestamp
        assert result.metadata.processing_timestamp <= result.end_timestamp
        assert 0 <= result.processing_time_ms < 60_000
        assert result.details == {}

    @pytest.mark.parametrize("way", WAYS_IN)
    def test_a_failure_with_the_gateway_on_can_be_traced(
        self, bronze: MagicMock, path: Path, way: str
    ) -> None:
        """An error after the check still names the level and an identifier.

        GIVEN a gateway that accepts the data and a layer that cannot store it
        WHEN the data is ingested
        THEN the failure carries the reason and the security details
        """
        bronze.ingest.side_effect = RuntimeError("disk full")
        service = DataIngestionService(bronze, enable_security_gateway=True)

        result = WAYS_IN[way](service, path)

        assert result.errors[0].endswith("disk full")
        details = result.details["security_info"]
        assert details["security_level"] is SecurityLevel.STANDARD
        assert details["security_gateway_enabled"] is True
        assert len(details["correlation_id"]) == 36

    @pytest.mark.parametrize("way", WAYS_IN)
    def test_a_refusal_keeps_the_findings(
        self, bronze: MagicMock, path: Path, way: str
    ) -> None:
        """The caller can see what the gateway found.

        GIVEN a gateway that refuses the data for two reasons
        WHEN the data is ingested
        THEN the message lists both and the details hold the whole answer
        """
        gateway = MagicMock()
        gateway.validate_file_operation.return_value = {"is_safe": True}
        answer = {
            "is_safe": False,
            "security_issues": ["script"],
            "validation_issues": ["too deep"],
        }
        gateway.sanitize_api_input.return_value = answer
        service = DataIngestionService(bronze, enable_security_gateway=True)
        service._security_gateway = gateway

        result = WAYS_IN[way](service, path)

        assert result.errors[0].endswith("failed: ['script', 'too deep']")
        details = dict(result.details["security_info"])
        assert len(details.pop("correlation_id")) == 36
        assert details == answer
        assert result.metadata.source_path == (path if way == "file" else Path("login"))


class TestSecuritySwitch:
    """The gateway can be turned on and off while the service is in use."""

    def test_the_new_level_applies(self, bronze: MagicMock) -> None:
        """Turning security on again replaces the gateway.

        GIVEN a service without a gateway
        WHEN security is turned on, turned to another level and turned off
        THEN configuration and gateway follow each time
        """
        service = DataIngestionService(bronze)
        assert service.security_gateway is None
        assert service.get_security_configuration() == {
            "security_level": SecurityLevel.STANDARD,
            "security_gateway_enabled": False,
        }

        service.enable_security("strict")
        strict = service.security_gateway
        assert strict is not None
        assert strict.security_level is SecurityLevel.STRICT
        assert service.security_gateway is strict
        configuration = service.get_security_configuration()
        assert configuration["security_level"] is SecurityLevel.STRICT
        assert configuration["security_gateway_enabled"] is True
        assert configuration["json_parser_config"] == strict.create_secure_json_parser()

        service.enable_security(SecurityLevel.PERMISSIVE)
        assert service.security_gateway is not strict
        assert service.security_level is SecurityLevel.PERMISSIVE

        service.disable_security()
        assert service.security_gateway is None
        assert service.enable_security_gateway is False
