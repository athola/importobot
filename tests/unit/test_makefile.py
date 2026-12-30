"""Tests for the targets of the Makefile."""

import re
from pathlib import Path

MAKEFILE = (Path(__file__).parents[2] / "Makefile").read_text("utf-8")
TARGETS = re.findall(r"^\.PHONY: ([\w-]+)$", MAKEFILE, re.M)


def test_help_lists_every_target() -> None:
    """A target that help leaves out is not found."""
    described = re.findall(r'^\t@echo "  ([\w-]+) +- ', MAKEFILE, re.M)
    assert sorted(described) == sorted(TARGETS)


def test_scripts_package_is_installed_where_it_is_used() -> None:
    """The documented setup, "uv sync --dev", leaves this package out."""
    uses = re.findall(
        r"^\tuv run .*(?:-m importobot_scripts|interactive-demo|generate-\w+-tests).*$",
        MAKEFILE,
        re.M,
    )
    assert uses
    assert [line for line in uses if "--all-packages" not in line] == []


def test_a_given_uv_cache_is_kept() -> None:
    """CI restores a cache and names it in the environment."""
    assert re.search(r"^export UV_CACHE_DIR \?= ", MAKEFILE, re.M)
