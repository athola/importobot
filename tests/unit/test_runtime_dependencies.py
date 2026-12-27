"""Guard against runtime imports that only dev dependencies satisfy."""

import ast
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Import name -> distribution name, where they differ.
DISTRIBUTIONS = {"yaml": "pyyaml", "robot": "robotframework"}

# Modules that are opt-in and document their own extra.
OPTIONAL_IMPORTS = {
    "src/importobot/medallion/bronze/p_e_not_h_learner.py": {"numpy"},
}


def _declared_dependencies() -> set[str]:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r"^dependencies = \[(.*?)^\]", text, re.MULTILINE | re.DOTALL)
    assert match is not None
    names = re.findall(r'^\s*"([A-Za-z0-9_.-]+)', match.group(1), re.MULTILINE)
    return {name.lower().replace("_", "-") for name in names}


def _unguarded_imports(path: Path) -> set[str]:
    """Return packages imported at module level outside try/if blocks."""
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_unguarded_third_party_imports_are_runtime_dependencies() -> None:
    """A plain ``pip install importobot`` must satisfy every hard import."""
    declared = _declared_dependencies()
    first_party = {"importobot", "importobot_enterprise"}
    undeclared: dict[str, set[str]] = {}

    for path in (REPO_ROOT / "src").rglob("*.py"):
        relative = path.relative_to(REPO_ROOT).as_posix()
        third_party = (
            _unguarded_imports(path)
            - set(sys.stdlib_module_names)
            - first_party
            - OPTIONAL_IMPORTS.get(relative, set())
        )
        missing = {
            name
            for name in third_party
            if DISTRIBUTIONS.get(name, name).lower().replace("_", "-") not in declared
        }
        if missing:
            undeclared[relative] = missing

    assert undeclared == {}
