"""Tests for secrets detector."""

import re
from pathlib import Path

import pytest

from importobot.utils.secrets_detector import SecretFinding, SecretsDetector


def test_detector_identifies_password_exposure() -> None:
    detector = SecretsDetector()
    findings = detector.scan({"value": "password=SuperSecret123"})
    assert findings
    assert any(f.secret_type == "Password" for f in findings)


def test_detector_handles_safe_data() -> None:
    detector = SecretsDetector()
    findings = detector.scan({"value": "username=demo"})
    assert findings == []


EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
EXAMPLE_FILES = sorted(
    path
    for folder in ("json", "resources")
    for path in (EXAMPLES / folder).rglob("*")
    if path.suffix in {".json", ".resource", ".robot", ".txt", ".yaml", ".yml", ".md"}
)
# Made-up logins that the examples show, Robot variables and locators
DEMO_VALUES = re.compile(
    r"(?:Test|Mobile)123!|password123|\$\{[^}]*\}|Password authentication"
)


def _secrets_in(text: str) -> list[SecretFinding]:
    return SecretsDetector().scan({"content": DEMO_VALUES.sub("demo", text)})


def test_the_examples_are_found() -> None:
    assert len(EXAMPLE_FILES) > 20


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda path: path.name)
def test_examples_are_free_of_secrets(path: Path) -> None:
    assert _secrets_in(path.read_text(encoding="utf-8")) == []


def test_a_real_looking_secret_in_an_example_is_found() -> None:
    assert _secrets_in("password: Test123!") == []
    assert _secrets_in("password: Tr0ub4dor&3") != []
