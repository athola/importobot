"""Internal service implementations.

The classes in this package power Importobot's own workflows and are **not**
part of the public API surface. Import stability is only guaranteed through
`importobot.JsonToRobotConverter` and the modules under `importobot.api`.
"""

from typing import NoReturn

__all__: list[str] = []


def __getattr__(name: str) -> NoReturn:
    """Explain that the package is internal.

    It has to be an AttributeError: Python then goes on to look for a module of
    that name, which makes ``from importobot.services import module`` work.
    """
    raise AttributeError(
        f"{__name__!r} has no public attribute {name!r}; the package is internal. "
        "Import concrete modules directly or use importobot.api.* helpers."
    )
