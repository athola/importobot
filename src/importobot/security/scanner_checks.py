"""Scan functions for template security scanning.

Individual scan functions for detecting credentials, suspicious variables,
hardcoded patterns, and Robot Framework-specific security issues.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from importobot.security.credential_patterns import reads_as_words
from importobot.security.scanner_types import SecurityIssue

if TYPE_CHECKING:
    from importobot.security.credential_patterns import CredentialPatternRegistry


def scan_for_credentials(
    content: str,
    file_path: str,
    credential_registry: CredentialPatternRegistry,
    safe_keywords: set[str],
    get_context_fn: Any,
    *,
    min_confidence: float = 0.7,
) -> list[SecurityIssue]:
    """Scan content for credential patterns.

    Args:
        content: Content to scan
        file_path: File being scanned
        credential_registry: Registry of credential patterns
        safe_keywords: Set of keywords indicating safe content
        get_context_fn: Function to get context around a match
        min_confidence: Minimum confidence threshold for pattern matches
            (PR #90 review C8 - now actually forwarded to the registry
            search rather than ignored).

    Returns:
        List of SecurityIssue objects
    """
    issues = []
    matches = credential_registry.search_text(content, min_confidence=min_confidence)

    for match in matches:
        # Check if this is likely a false positive (safe keywords)
        if _is_false_positive(match["match_text"], safe_keywords):
            continue

        credential_type = match["credential_type"].upper()
        base_severity = match.get("severity", "high").lower()
        confidence = match["confidence"]

        # Adjust severity based on confidence (false positive reduction)
        if confidence < 0.4:
            adjusted_severity = "low"
        elif confidence < 0.6:
            adjusted_severity = "medium"
        else:
            adjusted_severity = base_severity

        issue = SecurityIssue(
            issue_type="credential",
            severity=adjusted_severity,
            file_path=file_path,
            line_number=match["line_number"],
            column_number=match["start_pos"]
            - content.rfind("\n", 0, match["start_pos"]),
            description=match["pattern"],
            match_text=match["match_text"],
            confidence=match["confidence"],
            remediation=match["remediation"],
            context=get_context_fn(content, match["line_number"]),
            rule_id=f"CRED_{credential_type}_{adjusted_severity.upper()}",
        )
        issues.append(issue)

    return issues


def scan_for_suspicious_variables(
    content: str,
    file_path: str,
    lines: list[str],
    suspicious_variables: set[str],
    safe_keywords: set[str],
    placeholder_indicators: tuple[str, ...],
) -> list[SecurityIssue]:
    """Scan for suspicious variable names.

    Args:
        content: Content to scan
        file_path: File being scanned
        lines: Lines of content
        suspicious_variables: Set of suspicious variable names
        safe_keywords: Set of keywords indicating safe content
        placeholder_indicators: Tuple of strings indicating placeholder content

    Returns:
        List of SecurityIssue objects
    """
    issues = []

    # Robot Framework variable patterns
    variable_patterns = [
        r"\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}",  # ${VARIABLE}
        r"\$\{([a-zA-Z_][a-zA-Z0-9_]*)\s+",  # ${VARIABLE} with following content
        r"(?<![a-zA-Z0-9_])([a-zA-Z_][a-zA-Z0-9_]*)\s*=",  # VARIABLE = value
    ]

    for line_num, line in enumerate(lines, 1):
        for pattern in variable_patterns:
            matches = re.finditer(pattern, line)
            for match in matches:
                var_name = match.group(1).lower()

                # Check if variable name is suspicious
                if _is_suspicious_variable(var_name, suspicious_variables):
                    if _marked_as_placeholder(
                        line[match.end() :],
                        lines[line_num - 2] if line_num > 1 else "",
                        safe_keywords,
                        placeholder_indicators,
                    ):
                        continue

                    issue = SecurityIssue(
                        issue_type="suspicious_variable",
                        severity=_get_variable_severity(var_name),
                        file_path=file_path,
                        line_number=line_num,
                        column_number=match.start(),
                        description=f"Suspicious variable name: {var_name}",
                        match_text=match.group(0),
                        confidence=0.8,
                        remediation=(
                            "Use generic variable names or load from environment"
                        ),
                        context=line.strip(),
                        rule_id=f"SUSPICIOUS_VAR_{var_name.upper()}",
                    )
                    issues.append(issue)

    return issues


def scan_for_hardcoded_patterns(
    content: str,
    file_path: str,
    lines: list[str],
    hardcoded_patterns: list[dict[str, Any]],
    safe_keywords: set[str],
) -> list[SecurityIssue]:
    """Scan for hardcoded value patterns.

    Args:
        content: Content to scan
        file_path: File being scanned
        lines: Lines of content
        hardcoded_patterns: List of pattern dictionaries
        safe_keywords: Set of keywords indicating safe content

    Returns:
        List of SecurityIssue objects
    """
    issues = []

    for line_num, line in enumerate(lines, 1):
        comment_text = _split_comment(line)[1]

        for pattern_config in hardcoded_patterns:
            matches = re.finditer(pattern_config["pattern"], line)
            for match in matches:
                # Check if this is likely a false positive
                if _is_false_positive(match.group(0), safe_keywords):
                    continue
                if _comment_marks_example(comment_text, safe_keywords):
                    continue

                issue = SecurityIssue(
                    issue_type="hardcoded_value",
                    severity=pattern_config["severity"],
                    file_path=file_path,
                    line_number=line_num,
                    column_number=match.start(),
                    description=pattern_config["description"],
                    match_text=match.group(0),
                    confidence=0.9,
                    remediation=pattern_config["remediation"],
                    context=line.strip(),
                    rule_id=f"HARDCODED_{pattern_config['name'].upper()}",
                )
                issues.append(issue)

    return issues


def scan_for_robot_framework_issues(
    content: str,
    file_path: str,
    lines: list[str],
    robot_patterns: list[dict[str, Any]],
) -> list[SecurityIssue]:
    """Scan for Robot Framework specific security issues.

    Args:
        content: Content to scan
        file_path: File being scanned
        lines: Lines of content
        robot_patterns: List of Robot Framework-specific pattern dictionaries

    Returns:
        List of SecurityIssue objects
    """
    issues = []

    for line_num, line in enumerate(lines, 1):
        for pattern_config in robot_patterns:
            if re.search(pattern_config["pattern"], line):
                issue = SecurityIssue(
                    issue_type="pattern",
                    severity=pattern_config["severity"],
                    file_path=file_path,
                    line_number=line_num,
                    column_number=0,
                    description=pattern_config["description"],
                    match_text=line.strip(),
                    confidence=0.7,
                    remediation=pattern_config["remediation"],
                    context=line.strip(),
                    rule_id=f"ROBOT_{pattern_config['name'].upper()}",
                )
                issues.append(issue)

    return issues


# =============================================================================
# HELPER FUNCTIONS (used internally by scan functions)
# =============================================================================


_SAFE_KEYWORD_CACHE: dict[frozenset[str], re.Pattern[str]] = {}


def _safe_keyword_pattern(safe_keywords: set[str]) -> re.Pattern[str] | None:
    """Compile (and cache) a whole-word regex for the safe keyword set.

    Whole-word matching prevents substrings inside real credential names
    (e.g. ``test`` inside ``testdb123``, ``foo`` inside ``foo.bar.com``)
    from suppressing detections.
    """
    if not safe_keywords:
        return None
    key = frozenset(safe_keywords)
    cached = _SAFE_KEYWORD_CACHE.get(key)
    if cached is not None:
        return cached
    alternation = "|".join(re.escape(k) for k in sorted(safe_keywords))
    compiled = re.compile(rf"(?<![A-Za-z0-9_])({alternation})(?![A-Za-z0-9_])", re.I)
    _SAFE_KEYWORD_CACHE[key] = compiled
    return compiled


def _is_false_positive(text: str, safe_keywords: set[str]) -> bool:
    """Check if a match is a placeholder rather than a real value.

    A safe keyword has to be a whole word, in a value that consists of words.
    Inside a random value it says nothing about the value.
    """
    pattern = _safe_keyword_pattern(safe_keywords)
    if pattern is None:
        return False
    return any(
        pattern.search(token) and reads_as_words(token) for token in text.split()
    )


def _split_comment(line: str) -> tuple[str, str]:
    """Split a line into its content and its comment, if it has one."""
    match = re.search(r"(?:^|\s)#", line)
    if match is None:
        return line, ""
    return line[: match.start()], line[match.end() :]


def _comment_marks_example(comment: str, safe_keywords: set[str]) -> bool:
    """Check if a comment says that the value next to it is an example.

    "your" is only a sign inside a value: "# your prod password" describes a
    real one.
    """
    pattern = _safe_keyword_pattern(safe_keywords - {"your"})
    return pattern is not None and pattern.search(comment) is not None


def _marked_as_placeholder(
    rest_of_line: str,
    previous_line: str,
    safe_keywords: set[str],
    placeholder_indicators: tuple[str, ...],
) -> bool:
    """Check if a variable's value or a comment on it says it is a placeholder."""
    value, comment = _split_comment(rest_of_line)
    before, comment_above = _split_comment(previous_line)
    if before.strip():
        comment_above = ""

    if _is_false_positive(value, safe_keywords) or (
        _is_placeholder_context(value, placeholder_indicators)
        and all(map(reads_as_words, value.split()))
    ):
        return True
    return any(
        _comment_marks_example(text, safe_keywords)
        or _is_placeholder_context(text, placeholder_indicators)
        for text in (comment, comment_above)
    )


def _contains_safe_keywords(text: str, safe_keywords: set[str]) -> bool:
    """Check if text contains safe keywords as whole words."""
    return _is_false_positive(text, safe_keywords)


def _is_placeholder_context(
    context: str, placeholder_indicators: tuple[str, ...]
) -> bool:
    """Check if the context indicates placeholder/example content.

    Args:
        context: Text context around the match
        placeholder_indicators: Tuple of strings indicating placeholder content

    Returns:
        True if context suggests placeholder content
    """
    context_lower = context.lower()
    return any(indicator in context_lower for indicator in placeholder_indicators)


def _is_suspicious_variable(var_name: str, suspicious_variables: set[str]) -> bool:
    """Determine whether a variable name is suspicious.

    Args:
        var_name: Variable name to check
        suspicious_variables: Set of suspicious variable names

    Returns:
        True if the variable name is suspicious
    """
    substrings = (
        "password",
        "secret",
        "token",
        "apikey",
        "api_key",
        "credential",
        "key",
    )
    return var_name in suspicious_variables or any(
        substring in var_name for substring in substrings
    )


def _get_variable_severity(var_name: str) -> str:
    """Get severity level for a suspicious variable.

    Args:
        var_name: Variable name to assess

    Returns:
        Severity level string ("low", "medium", "high", "critical")
    """
    # Import here to avoid circular dependency
    from importobot.security.scanner_patterns import (  # noqa: PLC0415
        CRITICAL_SEVERITY_VARIABLES,
        HIGH_SEVERITY_VARIABLES,
    )

    var_name_lower = var_name.lower()
    if var_name_lower in CRITICAL_SEVERITY_VARIABLES:
        return "critical"
    elif var_name_lower in HIGH_SEVERITY_VARIABLES:
        return "high"
    else:
        return "medium"


# Internal utility - not part of public API
__all__: list[str] = []
