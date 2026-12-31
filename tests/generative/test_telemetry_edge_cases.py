"""Generative tests for telemetry edge cases.

Property-based and fuzz testing to discover edge cases:
- Extreme parameter values
- Unusual data types
- Malformed inputs
- Boundary conditions
- Unicode and special characters
"""

import json
import os
import sys
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from importobot.telemetry import (
    TelemetryClient,
)
from importobot.utils.env import flag_from_env, float_from_env, int_from_env


def _parsed(convert: Callable[[str], float], text: str, default: float) -> float:
    """Return the number in a text, or the default if there is none."""
    try:
        return convert(text)
    except ValueError:
        return default


class TestExtremParameterValues:
    """Test telemetry with extreme parameter values."""

    @given(
        st.floats(
            min_value=0.0,
            max_value=1e10,
            allow_nan=False,
            allow_infinity=False,
        )
    )
    def test_extreme_interval_values(self, interval: int) -> None:
        """Client should handle very large interval values."""
        client = TelemetryClient(min_emit_interval=interval, min_sample_delta=100)
        assert client._min_emit_interval == interval

    @given(st.integers(min_value=0, max_value=1_000_000_000))
    def test_extreme_sample_delta_values(self, delta: int) -> None:
        """Client should handle very large sample delta values."""
        client = TelemetryClient(min_emit_interval=60.0, min_sample_delta=delta)
        assert client._min_sample_delta == delta

    @given(
        st.integers(min_value=0, max_value=sys.maxsize),
        st.integers(min_value=0, max_value=sys.maxsize),
    )
    def test_extreme_hit_miss_counts(self, hits: int, misses: int) -> None:
        """Client should handle very large hit/miss counts."""
        # Limit total to avoid overflow in test execution
        assume(hits + misses < 1_000_000_000)

        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics("cache", hits=hits, misses=misses)

        if emitted:
            payload = emitted[0][1]
            assert payload["hits"] == hits
            assert payload["misses"] == misses
            assert payload["total_requests"] == hits + misses


class TestUnusualDataTypes:
    """Test telemetry with unusual data types in extras."""

    @given(
        st.dictionaries(
            st.text(min_size=1, max_size=20),
            st.one_of(
                st.integers(),
                st.floats(allow_nan=False, allow_infinity=False),
                st.text(),
                st.booleans(),
                st.none(),
            ),
            min_size=0,
            max_size=10,
        )
    )
    def test_various_extras_types(self, extras: Any) -> None:
        """Extras should handle various JSON-serializable types."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # Should not raise
        client.record_cache_metrics("cache", hits=10, misses=5, extras=extras)

        if emitted:
            payload = emitted[0][1]
            # Verify extras were merged
            for key in extras:
                assert key in payload

    def test_non_serializable_extras_handled(self) -> None:
        """Non-JSON-serializable extras should be handled gracefully."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        emitted: list[dict[str, object]] = []
        client.register_exporter(lambda _name, payload: emitted.append(payload))
        extras: dict[str, object] = {
            "decimal": Decimal("3.14"),
            "complex": complex(1, 2),
            "set": {1, 2, 3},
        }

        with patch("importobot.telemetry.logger") as logger:
            client.record_cache_metrics("cache", hits=10, misses=5, extras=extras)

        # A failing exporter is only logged, so look at what came out
        logger.exception.assert_not_called()
        logged = json.loads(logger.warning.call_args.args[2])
        assert logged["decimal"] == "3.14"
        (payload,) = emitted
        assert extras.items() <= payload.items()


class TestMalformedInputs:
    """Test telemetry with malformed inputs."""

    @given(st.text())
    def test_arbitrary_cache_names(self, cache_name: str) -> None:
        """Cache names should handle arbitrary strings."""
        assume(len(cache_name) > 0)  # Empty names might be invalid

        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics(cache_name, hits=10, misses=5)

        if emitted:
            assert emitted[0][1]["cache_name"] == cache_name

    @given(
        st.text(
            alphabet=st.characters(
                min_codepoint=0, max_codepoint=0x10FFFF, blacklist_categories=["Cs"]
            ),
            min_size=1,
            max_size=100,
        )
    )
    def test_unicode_cache_names(self, cache_name: str) -> None:
        """Cache names should handle full unicode range."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics(cache_name, hits=10, misses=5)

        if emitted:
            assert emitted[0][1]["cache_name"] == cache_name

    @given(st.text(min_size=0, max_size=1000).filter(lambda s: "\x00" not in s))
    def test_env_var_parsing_never_crashes(self, value: str) -> None:
        """Text that is no number gives the default (null bytes cannot be set)."""
        with patch.dict(os.environ, {"TEST_VAR_GEN": value}):
            flag = flag_from_env("TEST_VAR_GEN")
            number = float_from_env("TEST_VAR_GEN", default=1.0)
            whole = int_from_env("TEST_VAR_GEN", default=1)

        assert flag is (value.strip().lower() in {"1", "true", "yes", "on"})
        assert str(number) == str(_parsed(float, value, 1.0))
        assert whole == _parsed(int, value, 1)


class TestBoundaryConditions:
    """Test boundary conditions."""

    def test_zero_interval_zero_delta(self) -> None:
        """Zero interval and delta should allow all emissions."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # All calls should emit
        for i in range(10):
            client.record_cache_metrics("cache", hits=i, misses=i)

        assert len(emitted) == 10

    def test_maximum_interval_maximum_delta(self) -> None:
        """Maximum values should effectively disable emissions."""
        client = TelemetryClient(
            min_emit_interval=float("inf"),
            min_sample_delta=sys.maxsize,
        )
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # Only first call should emit
        for i in range(10):
            client.record_cache_metrics("cache", hits=i, misses=i)

        assert len(emitted) <= 2  # First emission + maybe one more

    @given(st.integers(min_value=-1000, max_value=1000))
    def test_negative_hits_misses_handled(self, value: int) -> None:
        """Negative values should be handled (even if semantically invalid)."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # Current implementation doesn't validate, so should not crash
        client.record_cache_metrics("cache", hits=value, misses=abs(value))

        if emitted:
            payload = emitted[0][1]
            assert "hits" in payload
            assert "misses" in payload


class TestSpecialCharactersAndEncoding:
    """Test handling of special characters and encoding edge cases."""

    @pytest.mark.parametrize(
        "cache_name",
        [
            "cache\x00null",
            "cache\ttab",
            "cache\nneolinek",
            "cache\r\nwindows",
            "special_chars_cache",
            "中文缓存",
            "עברית",
            "العربية",
            "cache'quote",
            'cache"doublequote',
            "cache\\backslash",
            "cache/slash",
            "cache<>brackets",
        ],
    )
    def test_special_character_cache_names(self, cache_name: str) -> None:
        """Cache names with special characters should be handled."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics(cache_name, hits=10, misses=5)

        if emitted:
            assert emitted[0][1]["cache_name"] == cache_name

    def test_very_long_cache_name(self) -> None:
        """Very long cache names should be handled."""
        cache_name = "cache_" * 1000  # 6000 characters
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics(cache_name, hits=10, misses=5)

        if emitted:
            assert emitted[0][1]["cache_name"] == cache_name

    @given(
        st.dictionaries(
            st.text(min_size=1, max_size=50),
            st.text(min_size=0, max_size=100),
            min_size=0,
            max_size=20,
        )
    )
    def test_extras_with_unicode_values(self, extras: Any) -> None:
        """Extras with unicode values should be handled."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics("cache", hits=10, misses=5, extras=extras)

        if emitted:
            payload = emitted[0][1]
            for key in extras:
                assert key in payload


class TestEdgeCaseCompositions:
    """Test combinations of edge cases."""

    @given(
        st.text(min_size=1, max_size=50),
        st.integers(min_value=0, max_value=1_000_000),
        st.integers(min_value=0, max_value=1_000_000),
        st.dictionaries(
            st.text(min_size=1, max_size=20),
            st.one_of(st.integers(), st.text(), st.booleans()),
            min_size=0,
            max_size=10,
        ),
    )
    @settings(max_examples=50)
    def test_combined_edge_cases(
        self, cache_name: str, hits: int, misses: int, extras: Any
    ) -> None:
        """Combination of edge cases should be handled robustly."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # Should not raise
        client.record_cache_metrics(cache_name, hits=hits, misses=misses, extras=extras)

        if emitted:
            payload = emitted[0][1]
            assert payload["cache_name"] == cache_name
            assert payload["hits"] == hits
            assert payload["misses"] == misses
            assert payload["total_requests"] == hits + misses

    def test_rapid_state_transitions(self) -> None:
        """A new client does not inherit the rate limit of the one before."""
        emitted: list[dict[str, object]] = []
        for _ in range(50):
            client = TelemetryClient(min_emit_interval=60.0, min_sample_delta=1000)
            client.register_exporter(lambda _name, payload: emitted.append(payload))
            client.record_cache_metrics("cache", hits=10, misses=5)

        assert len(emitted) == 50


class TestFloatingPointPrecision:
    """Test floating-point precision edge cases."""

    @given(
        st.integers(min_value=0, max_value=1_000_000),
        st.integers(min_value=1, max_value=1_000_000),  # Avoid division by zero
    )
    def test_hit_rate_precision(self, hits: int, total: int) -> None:
        """Hit rate calculation should maintain precision."""
        assume(hits <= total)
        misses = total - hits

        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        client.record_cache_metrics("cache", hits=hits, misses=misses)

        if emitted:
            payload = emitted[0][1]
            expected_rate = hits / total
            actual_rate = payload["hit_rate"]

            # Should be very close (within floating-point precision)
            assert isinstance(actual_rate, (int, float))
            assert abs(actual_rate - expected_rate) < 1e-10

    @given(
        st.floats(min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False)
    )
    def test_timestamp_precision(self, timestamp: float) -> None:
        """Timestamps should maintain precision."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        with pytest.MonkeyPatch.context() as m:
            m.setattr("time.time", lambda: timestamp)
            client.record_cache_metrics("cache", hits=10, misses=5)

        if emitted:
            recorded_timestamp = emitted[0][1]["timestamp"]
            assert isinstance(recorded_timestamp, (int, float))
            assert abs(recorded_timestamp - timestamp) < 1e-6


class TestConcurrentEdgeCases:
    """Test edge cases under concurrent access."""

    def test_concurrent_clear_and_record(self) -> None:
        """The client still works after threads cleared it while others recorded."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)

        def worker() -> None:
            for i in range(100):
                if i % 10 == 0:
                    client.clear_exporters()
                else:
                    client.record_cache_metrics("cache", hits=10, misses=5)

        with ThreadPoolExecutor(max_workers=5) as pool:
            for future in [pool.submit(worker) for _ in range(5)]:
                future.result()

        emitted: list[dict[str, object]] = []
        client.register_exporter(lambda _name, payload: emitted.append(payload))
        client.record_cache_metrics("cache", hits=7, misses=3)
        assert [payload["hits"] for payload in emitted] == [7]

        # Should complete without crash

    @given(st.lists(st.text(min_size=1, max_size=20), min_size=1, max_size=20))
    def test_concurrent_different_cache_names(self, cache_names: list[str]) -> None:
        """No event is lost or reported for another cache."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()
        emitted: list[object] = []
        client.register_exporter(
            lambda _name, payload: emitted.append(payload["cache_name"])
        )

        def worker(cache_name: str) -> None:
            for _ in range(10):
                client.record_cache_metrics(cache_name, hits=10, misses=5)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, cache_names))

        assert Counter(emitted) == Counter(cache_names * 10)

        # Should complete successfully


class TestRegressionCases:
    """Tests for specific regression scenarios."""

    def test_empty_string_cache_name_handled(self) -> None:
        """Empty cache name should be handled gracefully."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # Should not crash (though semantically questionable)
        client.record_cache_metrics("", hits=10, misses=5)

        if emitted:
            assert emitted[0][1]["cache_name"] == ""

    def test_none_extras_handled(self) -> None:
        """None as extras should be handled gracefully."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        emitted = []
        client.register_exporter(lambda n, p: emitted.append((n, p)))

        # Should not crash
        client.record_cache_metrics("cache", hits=10, misses=5, extras=None)

        if emitted:
            payload = emitted[0][1]
            assert "cache_name" in payload

    def test_exporter_that_modifies_payload(self) -> None:
        """Exporter modifying payload should not affect other exporters."""
        client = TelemetryClient(min_emit_interval=0.0, min_sample_delta=0)
        client.clear_exporters()

        payloads_received = []

        def mutating_exporter(_n: str, p: Any) -> None:
            p["modified"] = True
            payloads_received.append(("mutating", dict(p)))

        def observing_exporter(_n: str, p: Any) -> None:
            payloads_received.append(("observing", dict(p)))

        client.register_exporter(mutating_exporter)
        client.register_exporter(observing_exporter)

        client.record_cache_metrics("cache", hits=10, misses=5)

        received = dict(payloads_received)
        assert received["mutating"]["modified"] is True
        assert "modified" not in received["observing"]
