"""Regex compilation cache for improved performance.

This module provides a centralized cache for compiled regex patterns
to avoid repeated compilation of the same patterns.
"""

import re
from functools import lru_cache
from re import Pattern


def get_compiled_pattern(pattern: str, flags: int | re.RegexFlag = 0) -> Pattern[str]:
    r"""Get a compiled regex pattern, using cache for performance.

    Args:
        pattern: The regex pattern string
        flags: Regex flags (default: 0)

    Returns:
        Compiled regex pattern

    Example:
        >>> pattern = get_compiled_pattern(r'\d+')
        >>> pattern.findall('abc123def')
        ['123']
    """
    return _compile_pattern(pattern, flags)


@lru_cache(maxsize=512)
def _compile_pattern(pattern: str, flags: int) -> Pattern[str]:
    """Compile regex pattern with LRU caching.

    Args:
        pattern: The regex pattern string
        flags: Regex flags as integer

    Returns:
        Compiled regex pattern
    """
    return re.compile(pattern, flags)


__all__ = [
    "get_compiled_pattern",
]
