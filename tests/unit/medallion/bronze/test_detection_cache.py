"""Tests for DetectionCache configuration safeguards."""

import time
from typing import Any

import pytest

from importobot.medallion.bronze.detection_cache import DetectionCache
from importobot.medallion.interfaces.enums import SupportedFormat


class TestDetectionCacheConfiguration:
    """Validate limits, expiry and telemetry."""

    def test_detection_result_ttl_expires(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Cached detection results expire after the configured TTL."""
        cache = DetectionCache(ttl_seconds=1)
        data = {"sample": 1}
        cache.cache_detection_result(data, SupportedFormat.ZEPHYR)

        later = time.time() + 2
        monkeypatch.setattr(time, "time", lambda: later)

        assert cache.get_cached_detection_result(data) is None

    def test_detection_cache_emits_telemetry(
        self, telemetry_events: list[tuple[str, dict[str, Any]]]
    ) -> None:
        """Detection cache should emit telemetry for hit/miss accounting."""
        cache = DetectionCache()
        data = {"sample": 42}

        cache.get_cached_detection_result(data)
        cache.cache_detection_result(data, SupportedFormat.ZEPHYR)
        cache.get_cached_detection_result(data)

        assert telemetry_events
        event_name, payload = telemetry_events[-1]
        assert event_name == "cache_metrics"
        assert payload["cache_name"] == "detection_cache"

    def test_rejects_oversized_content(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Oversized payloads should be rejected and not cached."""
        cache = DetectionCache()
        monkeypatch.setattr(cache, "MAX_CONTENT_SIZE", 8, raising=False)

        large_data = {"payload": "A" * 20}
        cache.cache_detection_result(large_data, SupportedFormat.ZEPHYR)

        assert cache.get_cached_detection_result(large_data) is None
        stats = cache.get_stats()
        assert stats["detection_result_cache_size"] == 0
        assert stats["rejected_large_content"] == 2

    def test_eviction_metrics_include_counts(
        self, telemetry_events: list[tuple[str, dict[str, Any]]]
    ) -> None:
        """Evictions should be counted and surfaced via telemetry."""
        cache = DetectionCache(max_cache_size=2)
        cache.cache_detection_result({"id": 1}, SupportedFormat.ZEPHYR)
        cache.cache_detection_result({"id": 2}, SupportedFormat.ZEPHYR)
        cache.cache_detection_result({"id": 3}, SupportedFormat.ZEPHYR)

        stats = cache.get_stats()
        assert stats["detection_result_cache_size"] == 2
        assert stats["evictions"] == 1

        # Last telemetry entry should mention evictions
        event_name, payload = telemetry_events[-1]
        assert event_name == "cache_metrics"
        assert payload["evictions"] >= 1
