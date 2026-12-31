"""Contains internal core module implementations.

This module's contents are implementation details and should not be accessed
directly. Public API functionality is exposed through `importobot.api`.
"""

from typing import NoReturn

# No public exports - these are implementation details
# Access public functionality through importobot.api
__all__: list[str] = []


def __getattr__(name: str) -> NoReturn:
    """Explain that the package is internal.

    It has to be an AttributeError: Python then goes on to look for a module of
    that name, which makes ``from importobot.core import module`` work.
    """
    raise AttributeError(
        f"{__name__!r} has no public attribute {name!r}; the package is internal. "
        "Use importobot.api.* or documented helpers."
    )
