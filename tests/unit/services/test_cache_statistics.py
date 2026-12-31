"""The caches return the right entry and count what they did."""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import MagicMock

import pytest

from importobot.medallion.bronze import detection_cache
from importobot.medallion.bronze.detection_cache import DetectionCache
from importobot.medallion.interfaces.enums import SupportedFormat
from importobot.services.performance_cache import PerformanceCache


class TestPerformanceCache:
    """Text for one value is never returned for another."""

    @pytest.mark.parametrize(
        "values",
        [(1, True, 1.0), (0, False, 0.0), (True, 1), ((1,), (True,))],
        ids=str,
    )
    def test_equal_values_of_other_types_are_kept_apart(
        self, values: tuple[Any, ...]
    ) -> None:
        """Python calls 1 and True equal, but their text differs.

        GIVEN values that are equal but have different types
        WHEN each is asked for in turn
        THEN each gets its own text
        """
        cache = PerformanceCache()

        json_texts = [cache.get_cached_json_string(value) for value in values]
        lower_texts = [cache.get_cached_string_lower(value) for value in values]

        expected = [str(value).lower() for value in values]
        assert lower_texts == expected
        assert json_texts == [
            text.replace("(", "[").replace(",)", "]") for text in expected
        ]

    @pytest.mark.parametrize("kind", ["string", "json"])
    @pytest.mark.parametrize("make", [lambda n: f"Value {n}", lambda n: {"n": n}])
    def test_statistics_follow_the_lookups(self, kind: str, make: Any) -> None:
        """Hits, misses and sizes are counted and sent to telemetry.

        GIVEN a cache with room for two entries
        WHEN three values are looked up and the last one again
        THEN the oldest is evicted, and one hit and three misses are reported
        """
        telemetry = MagicMock()
        cache = PerformanceCache(2, ttl_seconds=60, telemetry_client=telemetry)
        lookup = (
            cache.get_cached_string_lower
            if kind == "string"
            else cache.get_cached_json_string
        )
        values = [make(number) for number in range(3)]
        for value in [*values, values[-1]]:
            lookup(value)

        size = {f"{name}_cache_size": 2 * (name == kind) for name in ("string", "json")}
        limits = {"max_cache_size": 2, "ttl_seconds": 60}
        assert cache.get_stats() == {
            "cache_hits": 1,
            "cache_misses": 3,
            "hit_rate_percent": 25.0,
            "cache_size": size["string_cache_size"],
            **size,
            **limits,
        }
        telemetry.record_cache_metrics.assert_called_with(
            "performance_cache",
            hits=1,
            misses=3,
            extras={**size, "manual_cache_size": 0, **limits},
        )
        lookup(values[0])
        assert cache.get_stats()["cache_misses"] == 4

    @pytest.mark.parametrize("kind", ["string", "json"])
    def test_an_entry_lives_as_long_as_it_is_used(
        self, monkeypatch: pytest.MonkeyPatch, kind: str
    ) -> None:
        """The lifetime starts again with each use.

        GIVEN an entry with a lifetime of ten seconds
        WHEN it is used every ten seconds and then left for eleven
        THEN only the last lookup is a miss
        """
        cache = PerformanceCache(ttl_seconds=10)
        lookup = getattr(
            cache,
            "get_cached_string_lower" if kind == "string" else "get_cached_json_string",
        )
        hits = []
        for now in (100.0, 110.0, 120.0, 131.0):
            monkeypatch.setattr(time, "time", lambda now=now: now)
            lookup("A")
            hits.append(cache.get_stats()["cache_hits"])

        assert hits == [0, 1, 2, 2]

    def test_a_new_cache_is_empty(self) -> None:
        """Statistics of an unused cache do not divide by zero.

        GIVEN a cache whose size makes no sense and that never expires
        WHEN its statistics are read
        THEN they are zero and the size is the default
        """
        stats = PerformanceCache(0, ttl_seconds=0).get_stats()

        assert (stats["cache_hits"], stats["cache_misses"]) == (0, 0)
        assert (stats["hit_rate_percent"], stats["ttl_seconds"]) == (0, 0)
        assert stats["max_cache_size"] == PerformanceCache().max_cache_size

    def test_values_can_be_stored_by_name(self) -> None:
        """The manual part keeps what it is given until it is cleared.

        GIVEN a value stored under a name
        WHEN the cache is cleared
        THEN the value was there before and is gone after
        """
        cache = PerformanceCache()
        cache.set("answer", 42)

        assert (cache.get("answer"), cache.get("question")) == (42, None)
        assert cache.get_stats()["cache_size"] == 1
        cache.clear_cache()
        assert cache.get("answer") is None


class TestDetectionCache:
    """The detection cache keeps the formats that were used last."""

    def test_the_least_used_result_is_evicted(self) -> None:
        """Reading a result protects it.

        GIVEN room for two results, of which the older one was just read
        WHEN a third one is stored
        THEN the unread one is gone and all of it is counted
        """
        telemetry = MagicMock()
        cache = DetectionCache(2, ttl_seconds=0, telemetry_client=telemetry)
        cache.cache_detection_result({"a": 1}, SupportedFormat.ZEPHYR)
        cache.cache_detection_result({"b": 1}, SupportedFormat.TESTRAIL)
        assert cache.get_cached_detection_result({"a": 1}) is SupportedFormat.ZEPHYR

        cache.cache_detection_result({"c": 1}, SupportedFormat.GENERIC)

        assert cache.get_cached_detection_result({"b": 1}) is None
        assert cache.get_cached_detection_result({"a": 1}) is SupportedFormat.ZEPHYR
        assert cache.get_cached_detection_result({"c": 1}) is SupportedFormat.GENERIC
        extras = {
            "hit_rate": 0.75,
            "rejected_large_content": 0,
            "detection_result_cache_size": 2,
            "evictions": 1,
            "ttl_seconds": 0,
        }
        assert cache.get_stats() == {"cache_hits": 3, "cache_misses": 1, **extras}
        telemetry.record_cache_metrics.assert_called_with(
            "detection_cache", hits=3, misses=1, extras={"max_cache_size": 2, **extras}
        )

        cache.clear_cache()
        assert cache.get_cached_detection_result({"a": 1}) is None
        assert cache.get_stats()["cache_misses"] == 1

    @pytest.mark.parametrize(
        ("elapsed", "minimum", "pause"),
        [(0.002, 5, 0.003), (0.005, 5, None), (0.009, 5, None), (0.0, 0, None)],
    )
    def test_a_fast_detection_is_slowed_down(
        self,
        monkeypatch: pytest.MonkeyPatch,
        elapsed: float,
        minimum: float,
        pause: float | None,
    ) -> None:
        """The time of a lookup does not tell whether the data was known.

        GIVEN a detection that took less or more than the minimum
        WHEN the minimum is enforced
        THEN only the time that is missing is waited for
        """
        sleep = MagicMock()
        clock = MagicMock(sleep=sleep, perf_counter=lambda: 8 + elapsed)
        monkeypatch.setattr(detection_cache, "time", clock)

        DetectionCache().enforce_min_detection_time(8, {}, min_time_ms=minimum)

        if pause is None:
            assert not [call for call in sleep.call_args_list if call.args[0] > 1e-9]
        else:
            sleep.assert_called_once_with(pytest.approx(pause))
