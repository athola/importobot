"""Performance optimization service with caching and lazy evaluation.

Addresses performance bottlenecks:
- Repeated string operations (str(data).lower())
- JSON serialization without caching
- Expensive computation repetition
"""

from __future__ import annotations

import importlib
import json
import time
from dataclasses import dataclass
from typing import Any, Protocol, cast

from importobot.config import (
    PERFORMANCE_CACHE_MAX_SIZE,
    PERFORMANCE_CACHE_TTL_SECONDS,
)
from importobot.telemetry import TelemetryClient, get_telemetry_client
from importobot.utils.logging import get_logger


class _NullTelemetry:
    """A no-op telemetry client for when telemetry is disabled."""

    def record_cache_metrics(  # pylint: disable=unused-argument
        self,
        cache_name: str,
        *,
        hits: int,
        misses: int,
        extras: dict[str, Any] | None = None,
    ) -> None:
        return None


logger = get_logger(__name__)


DEFAULT_MAX_SIZE = PERFORMANCE_CACHE_MAX_SIZE
DEFAULT_TTL_SECONDS = PERFORMANCE_CACHE_TTL_SECONDS


@dataclass(frozen=True)
class _CacheKey:
    """Internal cache key encapsulating namespace and identity semantics."""

    namespace: str
    value: Any
    uses_identity: bool

    def __hash__(self) -> int:  # pragma: no cover - dataclass default hash is fine
        return hash((self.namespace, self.value))


class PerformanceCache:
    """Centralized caching service for expensive operations.

    Dictionaries, lists and other objects are looked up by identity. If you
    change such an object after it was cached, the cache still returns the old
    text. Pass a new object, or call ``clear_cache()`` after the change.
    """

    def __init__(
        self,
        max_cache_size: int | None = None,
        *,
        ttl_seconds: int | None = None,
        telemetry_client: TelemetryClient | None = None,
    ) -> None:
        """Initialize performance cache.

        Args:
            max_cache_size: Maximum number of items to cache
            ttl_seconds: Optional TTL in seconds; 0 disables expiration
        """
        resolved_max = (
            max_cache_size if max_cache_size is not None else DEFAULT_MAX_SIZE
        )
        if resolved_max < 1:
            logger.warning(
                "Performance cache size %d must be >= 1; using default %d",
                resolved_max,
                DEFAULT_MAX_SIZE,
            )
            resolved_max = DEFAULT_MAX_SIZE
        self.max_cache_size = resolved_max

        resolved_ttl = ttl_seconds if ttl_seconds is not None else DEFAULT_TTL_SECONDS
        self._ttl_seconds: int | None = resolved_ttl if resolved_ttl > 0 else None
        # TTL evicts stale entries automatically; defaults to
        # `IMPORTOBOT_PERFORMANCE_CACHE_TTL_SECONDS`.

        self._string_cache: dict[_CacheKey, str] = {}
        self._string_identity_refs: dict[_CacheKey, Any] = {}
        self._string_cache_expiry: dict[_CacheKey, float] = {}
        self._json_cache: dict[_CacheKey, str] = {}
        self._json_identity_refs: dict[_CacheKey, Any] = {}
        self._json_cache_expiry: dict[_CacheKey, float] = {}
        self._manual_cache: dict[str, Any] = {}
        self._cache_hits = 0
        self._cache_misses = 0
        resolved_telemetry = telemetry_client or get_telemetry_client()
        self._telemetry: TelemetryClient | _NullTelemetry = (
            resolved_telemetry if resolved_telemetry is not None else _NullTelemetry()
        )
        logger.info("Initialized PerformanceCache with max_size=%d", resolved_max)

    def get_cached_string_lower(self, data: Any) -> str:
        """Get cached lowercase string representation.

        This replaces the expensive str(data).lower() pattern found across
        5 modules with O(n) conversion on every format detection call.

        Args:
            data: Data to convert to lowercase string

        Returns:
            Cached lowercase string representation
        """
        # Create a cache key from the data
        cache_key = self._build_cache_key("string", data)

        # Check cache first
        if cache_key in self._string_cache:
            current_time = time.time()
            if self._is_expired(
                self._string_cache_expiry.get(cache_key), now=current_time
            ) or (
                cache_key.uses_identity
                and self._string_identity_refs.get(cache_key) is not data
            ):
                self._evict_string_entry(cache_key)
            else:
                self._cache_hits += 1
                self._string_cache_expiry[cache_key] = current_time
                self._emit_cache_metrics()
                return self._string_cache[cache_key]

        # Cache miss - compute and store
        self._cache_misses += 1
        result = str(data).lower()

        # Manage cache size
        if len(self._string_cache) >= self.max_cache_size:
            self._evict_oldest_string_entry()

        self._string_cache[cache_key] = result
        self._string_cache_expiry[cache_key] = time.time()
        if cache_key.uses_identity:
            self._string_identity_refs[cache_key] = data
        else:
            self._string_identity_refs.pop(cache_key, None)
        self._emit_cache_metrics()
        return result

    def get_cached_json_string(self, data: Any) -> str:
        """Get cached JSON string representation.

        Addresses repeated JSON serialization without caching across 17 modules.

        Args:
            data: Data to serialize to JSON

        Returns:
            Cached JSON string representation
        """
        cache_key = self._build_cache_key("json", data)

        if cache_key in self._json_cache:
            current_time = time.time()
            if self._is_expired(
                self._json_cache_expiry.get(cache_key), now=current_time
            ) or (
                cache_key.uses_identity
                and self._json_identity_refs.get(cache_key) is not data
            ):
                self._evict_json_entry(cache_key)
            else:
                self._cache_hits += 1
                self._json_cache_expiry[cache_key] = current_time
                self._emit_cache_metrics()
                return self._json_cache[cache_key]

        self._cache_misses += 1
        result = json.dumps(data, sort_keys=True, separators=(",", ":"))

        if len(self._json_cache) >= self.max_cache_size:
            self._evict_oldest_json_entry()

        self._json_cache[cache_key] = result
        self._json_cache_expiry[cache_key] = time.time()
        if cache_key.uses_identity:
            self._json_identity_refs[cache_key] = data
        else:
            self._json_identity_refs.pop(cache_key, None)
        self._emit_cache_metrics()
        return result

    def clear_cache(self) -> None:
        """Clear all caches."""
        self._string_cache.clear()
        self._string_identity_refs.clear()
        self._string_cache_expiry.clear()
        self._json_cache.clear()
        self._json_identity_refs.clear()
        self._json_cache_expiry.clear()
        self._manual_cache.clear()
        self._emit_cache_metrics()
        logger.info("Performance caches cleared")

    def get_stats(self) -> dict[str, Any]:
        """Get cache performance statistics."""
        total_requests = self._cache_hits + self._cache_misses
        hit_rate = (
            (self._cache_hits / total_requests * 100) if total_requests > 0 else 0
        )

        return {
            "cache_hits": self._cache_hits,
            "cache_misses": self._cache_misses,
            "hit_rate_percent": round(hit_rate, 2),
            "cache_size": len(self._string_cache) + len(self._manual_cache),
            "string_cache_size": len(self._string_cache),
            "json_cache_size": len(self._json_cache),
            "max_cache_size": self.max_cache_size,
            "ttl_seconds": self._ttl_seconds or 0,
        }

    def _emit_cache_metrics(self) -> None:
        """Emit cache performance metrics to telemetry."""
        if self._telemetry is not None:
            self._telemetry.record_cache_metrics(
                "performance_cache",
                hits=self._cache_hits,
                misses=self._cache_misses,
                extras={
                    "string_cache_size": len(self._string_cache),
                    "json_cache_size": len(self._json_cache),
                    "manual_cache_size": len(self._manual_cache),
                    "max_cache_size": self.max_cache_size,
                    "ttl_seconds": self._ttl_seconds or 0,
                },
            )

    def _build_cache_key(self, namespace: str, data: Any) -> _CacheKey:
        """Build an internal cache key without forcing serialization when possible."""
        # 1, True and 1.0 are equal but have different text, so the type is part of
        # the key. A tuple can hold them too, so it is found by identity instead.
        if isinstance(data, str | int | float | None):
            return _CacheKey(namespace, (type(data), data), False)
        return _CacheKey(namespace, id(data), True)

    def _evict_oldest_string_entry(self) -> None:
        """Evict the oldest entry from string cache (simple FIFO)."""
        if self._string_cache:
            oldest_key = next(iter(self._string_cache))
            self._evict_string_entry(oldest_key)

    def _evict_oldest_json_entry(self) -> None:
        """Evict the oldest entry from JSON cache (simple FIFO)."""
        if self._json_cache:
            oldest_key = next(iter(self._json_cache))
            self._evict_json_entry(oldest_key)

    def _evict_string_entry(self, cache_key: _CacheKey) -> None:
        """Evict a specific entry from the string cache."""
        self._string_cache.pop(cache_key, None)
        self._string_cache_expiry.pop(cache_key, None)
        self._string_identity_refs.pop(cache_key, None)

    def _evict_json_entry(self, cache_key: _CacheKey) -> None:
        """Evict a specific entry from the JSON cache."""
        self._json_cache.pop(cache_key, None)
        self._json_cache_expiry.pop(cache_key, None)
        self._json_identity_refs.pop(cache_key, None)

    def _is_expired(self, timestamp: float | None, *, now: float | None = None) -> bool:
        """Check if a cache entry has expired."""
        if self._ttl_seconds is None or timestamp is None:
            return False
        current = now if now is not None else time.time()
        return (current - timestamp) > self._ttl_seconds

    def set(self, key: str, value: Any) -> None:
        """Store a value in the manual cache segment."""
        self._manual_cache[key] = value

    def get(self, key: str) -> Any | None:
        """Retrieve a value from the manual cache segment."""
        return self._manual_cache.get(key)


class _SupportsPerformanceCache(Protocol):
    @property
    def performance_cache(self) -> PerformanceCache:
        """Return performance cache instance."""
        ...


def get_performance_cache() -> PerformanceCache:
    """Get the performance cache from the current application context."""
    context_module = importlib.import_module("importobot.context")
    context = cast(_SupportsPerformanceCache, context_module.get_context())
    return context.performance_cache


def cached_string_lower(data: Any) -> str:
    """Global function for cached string lowercasing.

    This can replace str(data).lower() calls throughout the codebase.
    """
    return get_performance_cache().get_cached_string_lower(data)
