# Performance Characteristics

This document outlines Importobot's performance characteristics.

## Key Performance Indicators

-   **Single-File Conversion**: Approximately 0.4 seconds on average for a medium-complexity file.
-   **Bulk Conversion**: Approximately 2.8 seconds for 25 files (averaging 0.11 seconds per file).
-   **Memory Footprint**: Increases by 1-3 MB for a single conversion and remains under 40 MB for a bulk conversion.
-   **Cache Hit Rate**: Achieves approximately 85% in typical usage.

These figures were recorded in October 2025 on a CI runner (Ubuntu 22.04, Python 3.12) and have not been measured again since. See [Performance Benchmarks](Performance-Benchmarks.md) for recent times.

## Performance Regressions

Treat a change beyond these limits as a regression:

-   **Single conversion time**: Greater than a 10% increase.
-   **Bulk conversion throughput**: Greater than a 15% decrease.
-   **Memory usage**: Greater than a 5 MB sustained increase.
-   **Cache hit rate**: Below 70%.

CI does not enforce these. Compare `make bench` results before and after a change to performance-sensitive code.

## Performance Optimizations

### JSON Cache Serialization

`PerformanceCache` looks up text, numbers and `None` by type and value, so `1` and `True` have separate entries. It looks up every other object by identity, which avoids serializing the object to find it.

If you change a dictionary or list after it was cached, the cache still returns the old text. Pass a new object, or call `clear_cache()` after the change. Do not rely on expiry: it is off by default, and with `IMPORTOBOT_PERFORMANCE_CACHE_TTL_SECONDS` set, every use of an entry starts its time again.
