"""The guides may only name imports, options, settings and files that exist."""

from __future__ import annotations

import ast
import importlib
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from importobot.cli.parser import create_parser
from importobot.medallion.interfaces.enums import SupportedFormat

ROOT = Path(__file__).parents[2]
# Decision records describe the code as it was when each decision was made.
GUIDES = [
    ROOT / "README.md",
    *(p for p in sorted((ROOT / "wiki").rglob("*.md")) if "ADR-" not in p.name),
]
PLATFORM_SETTINGS = {
    f"IMPORTOBOT_{fmt.name}_{suffix}"
    for fmt in SupportedFormat
    for suffix in ("API_URL", "TOKENS", "API_USER", "PROJECT")
}

each_guide = pytest.mark.parametrize(
    "guide", GUIDES, ids=lambda p: str(p.relative_to(ROOT))
)


def _blocks(guide: Path, *languages: str) -> Iterator[str]:
    text = guide.read_text(encoding="utf-8")
    for language, body in re.findall(r"^```(\w+)\n(.*?)^```", text, re.M | re.S):
        if language in languages:
            yield body


def _commands(guide: Path) -> Iterator[str]:
    for block in _blocks(guide, "bash", "sh"):
        for line in block.replace("\\\n", " ").splitlines():
            yield line.split(" #")[0]


def _is_importable(module: str, name: str) -> bool:
    if hasattr(importlib.import_module(module), name):
        return True
    try:
        importlib.import_module(f"{module}.{name}")
    except ModuleNotFoundError:
        return False
    return True


@each_guide
def test_python_samples_import_names_that_exist(guide: Path) -> None:
    missing = [
        f"{node.module}.{alias.name}"
        for block in _blocks(guide, "python")
        for node in ast.walk(ast.parse(block))
        if isinstance(node, ast.ImportFrom)
        and (node.module or "").split(".")[0] in {"importobot", "importobot_enterprise"}
        for alias in node.names
        if not _is_importable(node.module or "", alias.name)
    ]
    assert not missing


@each_guide
def test_commands_use_options_the_cli_accepts(guide: Path) -> None:
    accepted = set(create_parser()._option_string_actions)
    unknown = [
        option
        for command in _commands(guide)
        if re.match(r"\s*(uv run )?importobot\s", command)
        for option in re.findall(r"(?<!\S)--[a-z-]+", command)
        if option not in accepted
    ]
    assert not unknown


@each_guide
def test_documented_settings_are_read(guide: Path) -> None:
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "src").rglob("*.py")
        if ".claude" not in path.parts
    )
    documented = set(
        re.findall(r"IMPORTOBOT_[A-Z_]*[A-Z]", guide.read_text(encoding="utf-8"))
    )
    known = set(re.findall(r"IMPORTOBOT_[A-Z_]*[A-Z]", source)) | PLATFORM_SETTINGS
    assert not documented - known


@each_guide
def test_relative_links_resolve(guide: Path) -> None:
    text = re.sub(
        r"^```.*?^```", "", guide.read_text(encoding="utf-8"), flags=re.M | re.S
    )
    broken = [
        target
        for target in re.findall(r"\]\(([^)#\s]+)[^)]*\)", text)
        if "://" not in target
        and not target.startswith("mailto:")
        and not (guide.parent / target).exists()
    ]
    assert not broken


@each_guide
def test_make_targets_exist(guide: Path) -> None:
    targets = set(
        re.findall(r"^([\w-]+):", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M)
    )
    used = {
        target
        for command in _commands(guide)
        for target in re.findall(r"(?:^|&&|;)\s*make ([\w-]+)", command)
    }
    assert not used - targets
