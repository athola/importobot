"""Work out which libraries the generated keywords need."""

import re
from functools import lru_cache

from importobot.core.keywords_registry import RobotFrameworkKeywordRegistry
from importobot.core.pattern_matcher import RobotFrameworkLibrary

# Which library a bare keyword belongs to when several have it. Generators write
# the library out themselves whenever they mean another one.
_PREFERENCE = (
    RobotFrameworkLibrary.APPIUM_LIBRARY,
    RobotFrameworkLibrary.SELENIUM_LIBRARY,
    RobotFrameworkLibrary.OPERATING_SYSTEM,
    RobotFrameworkLibrary.SSH_LIBRARY,
    RobotFrameworkLibrary.TELNET,
)
_ASSIGNMENT = re.compile(r"[$@&]\{[^}]*\}\s?=?")
_RUNS_A_KEYWORD = ("runkeyword", "repeatkeyword", "waituntilkeyword")
_SEPARATOR = re.compile(r"\s{2,}|\t")


def _normalize(keyword: str) -> str:
    """Return a keyword the way Robot Framework compares names."""
    return keyword.replace(" ", "").replace("_", "").lower()


@lru_cache(maxsize=1)
def _keyword_owners() -> dict[str, tuple[RobotFrameworkLibrary, ...]]:
    """Map each known keyword to the libraries that have it."""
    libraries = {library.value: library for library in RobotFrameworkLibrary}
    owners: dict[str, tuple[RobotFrameworkLibrary, ...]] = {}
    for name, keywords in RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES.items():
        library = libraries.get(name)
        if library is None:
            continue
        for keyword in keywords:
            key = _normalize(keyword)
            owners[key] = (*owners.get(key, ()), library)
    return owners


def _split_line(line: str) -> tuple[int, list[str]]:
    """Return the cells of a line and the position of the keyword."""
    cells = _SEPARATOR.split(line.strip())
    position = next(
        (i for i, cell in enumerate(cells) if not _ASSIGNMENT.fullmatch(cell)), 0
    )
    return position, cells


def _owner(
    keyword: str, imported: set[RobotFrameworkLibrary]
) -> RobotFrameworkLibrary | None:
    """Return the library a keyword without a prefix belongs to."""
    owners = _keyword_owners().get(_normalize(keyword), ())
    if RobotFrameworkLibrary.APPIUM_LIBRARY not in imported:
        owners = tuple(
            library
            for library in owners
            if library is not RobotFrameworkLibrary.APPIUM_LIBRARY or len(owners) == 1
        )
    if RobotFrameworkLibrary.BUILTIN in owners or not owners:
        return None
    if len(owners) == 1:
        return owners[0]
    return next(library for library in _PREFERENCE if library in owners)


def required_libraries(
    lines: list[str], detected: set[RobotFrameworkLibrary]
) -> set[RobotFrameworkLibrary]:
    """Return the libraries of the keywords in the lines of a test."""
    prefixes = {library.value: library for library in RobotFrameworkLibrary}
    required: set[RobotFrameworkLibrary] = set()
    for line in lines:
        if not line.startswith(" ") or line.lstrip().startswith(("#", "[")):
            continue
        position, cells = _split_line(line)
        names = cells[position : position + 1]
        if names and _normalize(names[0]).startswith(_RUNS_A_KEYWORD):
            names = cells[position:]
        for name in names:
            library = prefixes.get(name.partition(".")[0]) or _owner(name, detected)
            if library and library is not RobotFrameworkLibrary.BUILTIN:
                required.add(library)
    return required


def qualify_shared_keywords(
    lines: list[str], imported: set[RobotFrameworkLibrary]
) -> list[str]:
    """Name the library of each keyword that several imported libraries have.

    Robot Framework refuses to choose between them.
    """
    result = []
    for line in lines:
        if line.startswith(" ") and not line.lstrip().startswith(("#", "[")):
            position, cells = _split_line(line)
            keyword = cells[position]
            owners = _keyword_owners().get(_normalize(keyword), ())
            library = _owner(keyword, imported)
            if library and len(imported.intersection(owners)) > 1:
                qualified = f"{library.value}.{keyword}"
                result.append(line.replace(keyword, qualified, 1))
                continue
        result.append(line)
    return result


__all__ = ["qualify_shared_keywords", "required_libraries"]
