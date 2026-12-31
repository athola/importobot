"""Internal utility modules - not part of public API.

This module contains implementation utilities and should not be accessed
directly. Use public validation functions through importobot.api.validation instead.
"""

from typing import NoReturn

# No public exports - these are implementation details
# Access public validation utilities through importobot.api.validation
__all__: list[str] = []


def __getattr__(name: str) -> NoReturn:
    """Explain that the package is internal.

    It has to be an AttributeError: Python then goes on to look for a module of
    that name, which makes ``from importobot.utils import module`` work.
    """
    raise AttributeError(
        f"{__name__!r} has no public attribute {name!r}; the package is internal. "
        "Use importobot.api.validation for supported utilities."
    )
