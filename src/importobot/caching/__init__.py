"""Provides a unified caching system for Importobot.

This module consolidates multiple scattered cache implementations into a single,
coherent hierarchy.

Importobot itself does not use it. It is deprecated and goes away in 0.2.0.
"""

import warnings

from importobot.caching.base import CacheConfig, CacheStrategy, EvictionPolicy
from importobot.caching.lru_cache import LRUCache, SecurityPolicy

warnings.warn(
    "importobot.caching is deprecated and will be removed in 0.2.0. "
    "Use functools.lru_cache or a caching library instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = [
    "CacheConfig",
    "CacheStrategy",
    "EvictionPolicy",
    "LRUCache",
    "SecurityPolicy",
]
