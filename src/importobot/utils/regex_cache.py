"""Regex compilation cache for improved performance.

This module provides a centralized cache for compiled regex patterns
to avoid repeated compilation of the same patterns.
"""

import re
from functools import lru_cache
from re import Pattern


@lru_cache(maxsize=512)
def get_compiled_pattern(pattern: str, flags: int | re.RegexFlag = 0) -> Pattern[str]:
    """Return the compiled pattern, compiling it only the first time."""
    return re.compile(pattern, flags)


__all__ = [
    "get_compiled_pattern",
]
