"""The gateway accepts ordinary test text and still finds markup."""

import json
import os
import threading
import time
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from importobot.medallion.interfaces.data_models import ProcessingResult
from importobot.services import security_gateway
from importobot.services.data_ingestion_service import (
    DataIngestionService,
    FileContentCache,
)
from importobot.services.security_gateway import SecurityError, SecurityGateway

ORDINARY = [
    "Save & Close",
    "total > 5",
    "a < b",
    "a &amp; b > c",
    "Enter <username> and <order-id>",
    "Select file: invoice.pdf",
    "Select file: /srv/invoices/may.pdf",
    "Open the user profile: admin",
    "Log in to the system (staging)",
    "Restart the operating system(s)",
    "Start the subprocess monitor",
    "Restart service; format disk report",
    "Test data: encode the picture in base64",
]


@pytest.fixture(params=["bleach", "lightweight"])
def gateway(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> SecurityGateway:
    """Return a gateway in each of the two sanitizing modes."""
    if request.param == "lightweight":
        monkeypatch.setattr(security_gateway, "bleach", None, raising=False)
    return SecurityGateway()


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_text_is_kept(gateway: SecurityGateway, text: str) -> None:
    """Symbols and placeholders are not markup."""
    result = gateway.sanitize_api_input({"step": text}, "json")
    assert result["is_safe"] is True
    assert result["sanitized_data"] == {"step": text}


@pytest.mark.parametrize(
    "text",
    [
        "<b>x</b>",
        "<svg>",
        "<script>x</script>",
        "<SCRIPT >x",
        "<user onclick=x>",
        "<user><script>x</script>",
    ],
)
def test_markup_is_still_found(gateway: SecurityGateway, text: str) -> None:
    """Real tags are removed and reported."""
    result = gateway.sanitize_api_input({"step": text}, "json")
    assert result["is_safe"] is False
    assert "<script" not in str(result["sanitized_data"]).lower()


@pytest.mark.parametrize(
    ("text", "issue"),
    [
        ("file:///etc/hosts", "File protocol reference detected"),
        ("FILE:/etc/hosts", "File protocol reference detected"),
        ("file:C:/secret.txt", "File protocol reference detected"),
        ("os.system('id')", "System command detected"),
        ('system ("id")', "System command detected"),
        ("system($cmd)", "System command detected"),
        ("os.system(s)", "System command detected"),
        ("os.system (cmd)", "System command detected"),
        ("exec(code)", "Python exec detected"),
        ("exec(s)", "Python exec detected"),
        ("exec (cmd)", "Python exec detected"),
        ("eval ('x')", "JavaScript eval detected"),
        ("eval(s)", "JavaScript eval detected"),
        ("eval (x)", "JavaScript eval detected"),
        ("subprocess.run(x)", "Subprocess usage detected"),
        ("import subprocess", "Subprocess usage detected"),
        ("from subprocess import run", "Subprocess usage detected"),
        ("dir; format c:", "Dangerous chained command detected"),
        ("dir; rm notes", "Dangerous chained command detected"),
        ("data:text/html;base64,PHN2Zz4=", "Base64-encoded data URI detected"),
        (
            "data: text/html; charset=utf-8; base64,PHN2Zz4=",
            "Base64-encoded data URI detected",
        ),
    ],
)
def test_code_is_still_found(gateway: SecurityGateway, text: str, issue: str) -> None:
    """Text that is a call, a command or an address is reported."""
    result = gateway.sanitize_api_input({"step": text}, "json")
    assert result["is_safe"] is False
    assert result["security_issues"] == [issue]


@pytest.mark.parametrize("piece", ["data:", "<a"])
def test_repeated_text_does_not_stall_the_gateway(
    gateway: SecurityGateway, piece: str
) -> None:
    """The time grows with the size of the text, not with its square.

    At 200 kB quadratic matching takes minutes, linear matching far below a second.
    """
    text = piece * (200_000 // len(piece))
    start = time.process_time()
    gateway.sanitize_api_input({"step": text}, "json")
    assert time.process_time() - start < 10


def test_large_json_text_is_refused(gateway: SecurityGateway) -> None:
    """Text over 10 MB is not parsed."""
    text = json.dumps({"step": "a" * (10 * 1024 * 1024)})
    result = gateway.sanitize_api_input(text, "json")
    assert result["is_safe"] is False
    assert result["sanitized_data"] is None
    assert "exceeds 10MB limit" in result["security_issues"][0]


def test_calls_are_allowed_again_after_the_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Old calls no longer count once the interval has passed."""
    now = 1000.0
    monkeypatch.setattr(security_gateway.time, "time", lambda: now)
    limited = SecurityGateway(rate_limit_max_calls=2, rate_limit_interval_seconds=60)
    limited.sanitize_api_input({"a": 1})
    now = 1040.0
    limited.sanitize_api_input({"a": 1})
    with pytest.raises(SecurityError, match="rate limited"):
        limited.sanitize_api_input({"a": 1})

    now = 1061.0  # the first call is too old to count, the second is not
    limited.sanitize_api_input({"a": 1})
    with pytest.raises(SecurityError, match="rate limited"):
        limited.sanitize_api_input({"a": 1})


@pytest.mark.parametrize("nested", [False, True])
def test_keys_are_scanned(gateway: SecurityGateway, nested: bool) -> None:
    """A script in a field name counts as much as one in a value."""
    data: dict[str, Any] = {"<script>x</script>": 1}
    result = gateway.sanitize_api_input({"a": [data]} if nested else data, "json")
    assert result["is_safe"] is False
    assert "<script" not in str(result["sanitized_data"])


def test_small_queue_does_not_switch_the_limit_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The queue must hold enough events to reach the limit."""
    monkeypatch.setenv("IMPORTOBOT_SECURITY_RATE_MAX_QUEUE", "1")
    limited = SecurityGateway(rate_limit_max_calls=2, rate_limit_interval_seconds=60)
    limited.sanitize_api_input({"a": 1})
    limited.sanitize_api_input({"a": 1})
    with pytest.raises(security_gateway.SecurityError):
        limited.sanitize_api_input({"a": 1})


def _service() -> tuple[DataIngestionService, Mock]:
    layer = Mock()
    layer.ingest.side_effect = lambda _data, _meta: Mock(
        spec=ProcessingResult, details={}
    )
    return DataIngestionService(layer, enable_security_gateway=True), layer


def test_bulk_ingestion_of_local_files_is_not_rate_limited(tmp_path: Path) -> None:
    """A folder with more files than the request limit is read completely."""
    paths: list[str | Path] = []
    for number in range(130):
        path = tmp_path / f"{number}.json"
        path.write_text('{"name": "T"}')
        paths.append(path)
    service, layer = _service()
    service.ingest_batch(paths)
    assert layer.ingest.call_count == 130


def test_limit_set_by_the_user_applies_to_ingestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Someone who sets the limit gets it."""
    monkeypatch.setenv("IMPORTOBOT_SECURITY_RATE_LIMIT", "1")
    service, layer = _service()
    service.ingest_data_dict({"a": 1})
    service.ingest_data_dict({"a": 1})
    assert layer.ingest.call_count == 1


def test_rejection_says_why_and_metadata_has_no_second_copy() -> None:
    """The reason is reported and the payload is stored once."""
    service, layer = _service()
    rejected = service.ingest_json_string("[1, 2]")
    assert "failed: []" not in str(rejected.errors)

    service.ingest_json_string(json.dumps({"name": "T"}))
    stored = layer.ingest.call_args.args[1].custom_metadata["security_validation"]
    assert "sanitized_data" not in stored
    assert stored["is_safe"] is True


class TestFileContentCache:
    """The cache stays correct when files change and threads share it."""

    def test_replacing_an_entry_counts_it_once(self, tmp_path: Path) -> None:
        """Growing a cached file past the free space ends with the right size."""
        path = tmp_path / "a"
        path.write_text("x")
        (tmp_path / "b").write_text("x")
        cache = FileContentCache(max_size_mb=1, ttl_seconds=0)
        cache.cache_content(path, "x" * 700_000)
        cache.cache_content(tmp_path / "b", "x" * 200_000)
        worker = threading.Thread(
            target=cache.cache_content, args=(path, "y" * 900_000), daemon=True
        )
        worker.start()
        worker.join(5)
        assert not worker.is_alive()
        assert cache._current_size_bytes == 900_000

    def test_write_during_the_read_is_noticed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The time stored belongs to the content that was read."""
        path = tmp_path / "a"
        path.write_text("OLD")
        service, _ = _service()
        cache = service._content_cache
        store = cache.cache_content

        def write_first(*args: Any, **kwargs: Any) -> None:
            path.write_text("NEW")
            stamp = path.stat().st_mtime + 5
            os.utime(path, (stamp, stamp))
            store(*args, **kwargs)

        monkeypatch.setattr(cache, "cache_content", write_first)
        service._read_file_content(path)
        monkeypatch.undo()
        assert service._read_file_content(path) == "NEW"

    def test_threads_share_the_cache(self, tmp_path: Path) -> None:
        """The size counter matches the entries after parallel use."""
        paths = [tmp_path / str(number) for number in range(12)]
        for path in paths:
            path.write_text("x")
        cache = FileContentCache(max_size_mb=1, ttl_seconds=0)
        failures: list[BaseException] = []

        def work() -> None:
            try:
                for _ in range(15):
                    for path in paths:
                        cache.cache_content(path, "z" * 200_000)
                        cache.get_cached_content(path)
            except BaseException as error:
                failures.append(error)

        workers = [threading.Thread(target=work, daemon=True) for _ in range(6)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(20)
        assert not any(worker.is_alive() for worker in workers)
        assert not failures
        assert cache._current_size_bytes == sum(
            entry["size"] for entry in cache._cache.values()
        )
