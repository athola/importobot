"""The template scanner finds real secrets and reports them as such."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, ClassVar

import pytest

from importobot.security.credential_patterns import CredentialPatternRegistry
from importobot.security.scanner_patterns import ScannerPatterns
from importobot.security.scanner_types import TemplateSecurityReport
from importobot.security.template_scanner import TemplateSecurityScanner

AWS_LINE = "aws_secret_access_key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYzzzzzzzKEY"


def _scan(tmp_path: Path, content: str) -> TemplateSecurityReport:
    file = tmp_path / "suite.robot"
    file.write_text(content, encoding="utf-8")
    return TemplateSecurityScanner().scan_template_file(file)


def test_critical_credentials_reach_the_summary(tmp_path: Path) -> None:
    """Upper-case severities were skipped by everything that counts them."""
    report = _scan(tmp_path, AWS_LINE)
    assert report.issues_by_severity.get("critical", 0) >= 1
    assert all(issue.severity.islower() for issue in report.issues)
    summary = TemplateSecurityScanner().generate_summary_report([report])
    assert "CRED_AWS_CRITICAL" in {i.rule_id for i in summary["critical_issues"]}


@pytest.mark.parametrize("kind", ["", "RSA ", "EC ", "DSA ", "ENCRYPTED ", "OPENSSH "])
def test_every_private_key_header_is_critical(tmp_path: Path, kind: str) -> None:
    """Only the plain and RSA headers were known."""
    report = _scan(tmp_path, f"-----BEGIN {kind}PRIVATE KEY-----\nMIIE\n")
    assert not report.is_safe
    assert report.issues_by_severity.get("critical", 0) >= 1


def test_an_earlier_variables_section_does_not_downgrade(tmp_path: Path) -> None:
    """The heading made every later finding in the file unimportant."""
    content = (
        "*** Variables ***\n${HOST}    db\n\n*** Test Cases ***\nCase\n"
        f"    Run    {AWS_LINE}\n"
    )
    found = {issue.rule_id for issue in _scan(tmp_path, content).issues}
    assert "CRED_AWS_CRITICAL" in found


@pytest.mark.parametrize(
    "line",
    [
        "password = Xk9#mQ-demo-7Lp",
        "password = Xk9mQ7Lp2v    # your prod password",
        "${PASSWORD}    Xk9#mQ-demo-7Lp",
    ],
)
def test_a_safe_word_does_not_hide_a_secret(tmp_path: Path, line: str) -> None:
    """Part of a random value says nothing about the value."""
    report = _scan(tmp_path, f"{line}\n")
    assert [i for i in report.issues if i.severity in {"critical", "high", "medium"}]


@pytest.mark.parametrize(
    "line",
    [
        "password = example-password",
        "password = <your password>",
    ],
)
def test_placeholders_are_still_ignored(tmp_path: Path, line: str) -> None:
    """Values made of words are not secrets."""
    assert _scan(tmp_path, f"{line}\n").is_safe


def test_a_value_marked_as_an_example_is_minor(tmp_path: Path) -> None:
    """The author said so, but the value itself looks real."""
    report = _scan(tmp_path, "password = Xk9mQ7Lp2v    # example only\n")
    assert set(report.issues_by_severity) == {"low"}


@pytest.mark.parametrize(
    "url",
    [
        "redis://:hunter2pass@localhost:6379",
        "mongodb+srv://user:hunter2pass@db",
        "postgresql://user:hunter2pass@db",
    ],
)
def test_database_urls(url: str) -> None:
    """The documented forms all match, with or without a user name."""
    matches = CredentialPatternRegistry().search_text(url)
    assert "database" in {match["credential_type"] for match in matches}


def test_resource_files_are_scanned(tmp_path: Path) -> None:
    """Shared keywords and variables live in ``.resource`` files."""
    (tmp_path / "shared.resource").write_text(AWS_LINE, encoding="utf-8")
    (report,) = TemplateSecurityScanner().scan_template_directory(tmp_path)
    assert not report.is_safe


def test_a_missing_directory_is_not_clean(tmp_path: Path) -> None:
    """No reports looked the same as nothing found."""
    with pytest.raises(NotADirectoryError):
        TemplateSecurityScanner().scan_template_directory(tmp_path / "absent")


@pytest.mark.parametrize(
    "content",
    [
        "aws_session_token" + " " * 20_000,
        "eyJ" * 7_000,
        "a" * 20_000,
        "redis://a:" * 4_000,
        "redis" * 4_000,
        "rm " * 7_000,
    ],
)
def test_scan_time_does_not_explode(tmp_path: Path, content: str) -> None:
    """Each of these took 5 to 20 seconds."""
    start = time.thread_time()
    _scan(tmp_path, content)
    assert time.thread_time() - start < 1.5


def test_a_subclass_changes_what_the_scanner_uses() -> None:
    """Every class variable of ScannerPatterns can be overridden."""

    class StrictPatterns(ScannerPatterns):
        CRITICAL_SEVERITY_VARS: ClassVar[set[str]] = {"my_token"}
        ROBOT_PATTERNS: ClassVar[list[dict[str, Any]]] = []

    text = "${MY_TOKEN}    abc\nLibrary    SeleniumLibrary\n"
    severities = [
        [(issue.rule_id, issue.severity) for issue in scanner._scan_content(text, "x")]
        for scanner in (
            TemplateSecurityScanner(),
            TemplateSecurityScanner(patterns=StrictPatterns),
        )
    ]
    assert severities == [
        [
            ("SUSPICIOUS_VAR_MY_TOKEN", "medium"),
            ("ROBOT_INSECURE_LIBRARY_IMPORT", "low"),
        ],
        [("SUSPICIOUS_VAR_MY_TOKEN", "critical")],
    ]


@pytest.mark.parametrize("comment", ["your prod password", "your-prod login"])
def test_your_in_a_comment_describes_a_real_value(comment: str) -> None:
    """The registry and the scanner agree on what marks a placeholder."""
    line = f"password: Xk9mQ27LpZ  # {comment}"
    (match,) = CredentialPatternRegistry().search_text(line, 0.0)
    assert match["confidence"] == 0.95


def test_your_inside_a_value_is_still_a_placeholder() -> None:
    """``your-password`` is what documentation puts where a value belongs."""
    (match,) = CredentialPatternRegistry().search_text("password: your-password", 0.0)
    assert match["confidence"] == 0.3


@pytest.mark.parametrize(
    ("token", "description"),
    [
        *(
            (f"gh{kind}_" + "a1B2" * 9, "GitHub access token")
            for kind in ("p", "o", "u", "s", "r")
        ),
        ("ghs_123456_" + "a1B2" * 9 + ".x-y_z", "GitHub access token"),
        ("github_" + "pat_" + "a1B2c3" * 13 + "_abc", "GitHub access token"),
        ("glpat-" + "a1B2_" * 4, "GitLab personal access token"),
        ("xoxb-" + "123456789012-abcDEF", "Slack token"),
    ],
)
def test_tokens_are_found_without_a_name(token: str, description: str) -> None:
    """The prefix is enough, whatever the variable is called."""
    (match,) = CredentialPatternRegistry().search_text(f"Run    login {token} now")
    assert (match["pattern"], match["match_text"]) == (description, token)
    assert (match["credential_type"], match["severity"]) == ("token", "critical")


@pytest.mark.parametrize("text", ["ghp_short", "xghp_" + "a1B2" * 9, "glpat-x", "xoxo"])
def test_text_that_only_resembles_a_token(text: str) -> None:
    """Short text and prefixes inside a word are not tokens."""
    assert CredentialPatternRegistry().search_text(text, 0.0) == []
