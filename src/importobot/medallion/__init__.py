"""Medallion architecture internals.

The Bronze/Silver/Gold layers are implementation details that power Importobot's
own ingestion pipelines. They are intentionally **not** part of the public API
surface and may change without notice.
"""

from typing import NoReturn

__all__: list[str] = []


def __getattr__(name: str) -> NoReturn:
    """Explain that the package is internal.

    It has to be an AttributeError: Python then goes on to look for a module of
    that name, which makes ``from importobot.medallion import module`` work.
    """
    raise AttributeError(
        f"{__name__!r} has no public attribute {name!r}; the package is internal. "
        "It is not covered by the stability guarantee."
    )
