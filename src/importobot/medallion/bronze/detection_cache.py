"""Remember the detected format of data that was seen before."""

from __future__ import annotations

import hashlib
import threading
import time
from collections import OrderedDict
from typing import Any

from importobot.config import (
    DETECTION_CACHE_MAX_SIZE,
    DETECTION_CACHE_MIN_DELAY_MS,
    DETECTION_CACHE_TTL_SECONDS,
    MAX_CACHE_CONTENT_SIZE_BYTES,
)
from importobot.medallion.interfaces.enums import SupportedFormat
from importobot.telemetry import TelemetryClient, get_telemetry_client


class DetectionCache:
    """Keeps recent detection results; threads can share it."""

    # Hashing larger data costs about as much as detecting its format
    MAX_CONTENT_SIZE = MAX_CACHE_CONTENT_SIZE_BYTES

    def __init__(
        self,
        max_cache_size: int | None = None,
        *,
        ttl_seconds: int | None = None,
        telemetry_client: TelemetryClient | None = None,
    ) -> None:
        """Initialize detection cache.

        A ttl_seconds of 0 keeps results until newer ones replace them. The
        default comes from IMPORTOBOT_DETECTION_CACHE_TTL_SECONDS.
        """
        self.max_cache_size = (
            max_cache_size if max_cache_size is not None else DETECTION_CACHE_MAX_SIZE
        )
        self._ttl_seconds = (
            ttl_seconds if ttl_seconds is not None else DETECTION_CACHE_TTL_SECONDS
        )
        self._lock = threading.Lock()
        # Each result with the time it was last used
        self._results: OrderedDict[str, tuple[SupportedFormat, float]] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._rejected = 0
        self._evictions = 0
        self._telemetry = telemetry_client or get_telemetry_client()

    def _key(self, data: Any) -> str | None:
        """Return the key for the data, or None if it is too large to keep."""
        # Not JSON, which turns the key 1 into "1"; formats only have text keys
        content = repr(data)
        if len(content) > self.MAX_CONTENT_SIZE:
            self._rejected += 1
            return None
        return hashlib.blake2b(content.encode("utf-8", "backslashreplace")).hexdigest()

    def cache_detection_result(self, data: Any, result: SupportedFormat) -> None:
        """Store the format detected for the data."""
        with self._lock:
            key = self._key(data)
            if key is None:
                return
            self._results[key] = (result, time.time())
            self._results.move_to_end(key)
            if len(self._results) > self.max_cache_size:
                self._results.popitem(last=False)
                self._evictions += 1
                self._emit_cache_metrics()

    def get_cached_detection_result(self, data: Any) -> SupportedFormat | None:
        """Return the format stored for the data, or None."""
        with self._lock:
            key = self._key(data)
            entry = self._results.get(key) if key else None
            if key and entry and self._is_expired(entry[1]):
                del self._results[key]
                entry = None
            if key and entry:
                self._hits += 1
                self._results[key] = (entry[0], time.time())
                self._results.move_to_end(key)
            else:
                self._misses += 1
            self._emit_cache_metrics()
            return entry[0] if entry else None

    def enforce_min_detection_time(
        self, start_time: float, data: Any, min_time_ms: float | None = None
    ) -> None:
        """Enforce minimum detection time to prevent timing attacks."""
        _ = data  # Mark as intentionally unused
        target_ms = (
            float(min_time_ms)
            if min_time_ms is not None
            else float(DETECTION_CACHE_MIN_DELAY_MS)
        )
        if target_ms <= 0:
            return

        elapsed_time = (time.perf_counter() - start_time) * 1000  # Convert to ms

        if elapsed_time < target_ms:
            # Add artificial delay to normalize timing
            # Convert back to seconds
            remaining_time = (target_ms - elapsed_time) / 1000.0
            time.sleep(remaining_time)

    def _is_expired(self, last_used: float) -> bool:
        return self._ttl_seconds > 0 and time.time() - last_used > self._ttl_seconds

    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        return {
            "cache_hits": self._hits,
            "cache_misses": self._misses,
            "hit_rate": self._hits / max(self._hits + self._misses, 1),
            "rejected_large_content": self._rejected,
            "detection_result_cache_size": len(self._results),
            "evictions": self._evictions,
            "ttl_seconds": self._ttl_seconds,
        }

    def clear_cache(self) -> None:
        """Clear the results and the statistics."""
        with self._lock:
            self._results.clear()
            self._hits = self._misses = self._rejected = self._evictions = 0
            self._emit_cache_metrics()

    def _emit_cache_metrics(self) -> None:
        if self._telemetry is not None:
            extras = self.get_stats()
            hits, misses = extras.pop("cache_hits"), extras.pop("cache_misses")
            self._telemetry.record_cache_metrics(
                "detection_cache",
                hits=hits,
                misses=misses,
                extras={"max_cache_size": self.max_cache_size, **extras},
            )


__all__ = ["DetectionCache"]
