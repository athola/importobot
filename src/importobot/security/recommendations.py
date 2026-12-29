"""Security recommendations and guidelines.

Provides security guidelines for SSH, database, web operations,
and general test automation security.
"""

from typing import Any

SSH_SECURITY_GUIDELINES = [
    "SSH Security Guidelines:",
    "• Use key-based authentication instead of passwords",
    "• Implement connection timeouts (default: 30 seconds)",
    "• Validate host key fingerprints in production",
    "• Use dedicated test environments, not production systems",
    "• Limit SSH user privileges to minimum required",
    "• Log all SSH operations for audit trails",
    "• Never hardcode credentials in test scripts",
    "• Use environment variables or secure vaults for secrets",
    "• Implement proper error handling to avoid information disclosure",
    "• Regular security audits of SSH configurations",
    "• Monitor for unusual SSH activity patterns",
    "• Implement continuous monitoring and alerting",
    "• Restrict network access to SSH services",
    "• Use strong encryption algorithms and key sizes",
]


def get_ssh_security_guidelines() -> list[str]:
    """Get SSH security guidelines for test automation.

    Returns:
        List of SSH security guideline strings
    """
    return SSH_SECURITY_GUIDELINES


def _mentions(value: Any, words: tuple[str, ...]) -> bool:
    """Return whether the text of a value contains one of the words."""
    text = str(value).lower()
    return any(word in text for word in words)


def generate_security_recommendations(test_data: dict[str, Any]) -> list[str]:
    """Generate security recommendations for test case.

    Analyzes test data and generates relevant security recommendations
    based on detected operation types (SSH, database, web).

    Args:
        test_data: Dictionary containing test case data

    Returns:
        List of security recommendation strings
    """
    recommendations = []

    # Check for SSH usage
    if any(
        _mentions(value, ("ssh",)) or _mentions(key, ("ssh",))
        for key, value in test_data.items()
    ):
        recommendations.extend(
            [
                "Use key-based authentication instead of passwords for SSH",
                "Implement connection timeouts for SSH operations",
                "Use dedicated test environments, not production systems",
                "Validate host key fingerprints in automated tests",
            ]
        )

    # Check for database operations
    if any(
        _mentions(value, ("database", "sql", "select", "insert", "update", "delete"))
        or _mentions(key, ("database", "query"))
        for key, value in test_data.items()
    ):
        recommendations.extend(
            [
                "Use parameterized queries to prevent SQL injection",
                "Test with minimal database privileges",
                "Sanitize all user inputs in database tests",
            ]
        )

    # Check for web operations
    if any(
        _mentions(value, ("browser", "web")) or _mentions(key, ("browser", "url"))
        for key, value in test_data.items()
    ):
        recommendations.extend(
            [
                "TIP: Validate all form inputs for XSS prevention",
                "TIP: Test authentication and authorization flows",
                "TIP: Use secure test data, avoid production credentials",
            ]
        )

    return recommendations


def extract_security_warnings(keyword_info: dict[str, Any]) -> list[str]:
    """Extract security warnings from keyword information.

    Args:
        keyword_info: Dictionary containing keyword information

    Returns:
        List of security warnings and notes
    """
    warnings = []
    if "security_warning" in keyword_info:
        warnings.append(keyword_info["security_warning"])
    if "security_note" in keyword_info:
        warnings.append(keyword_info["security_note"])
    return warnings


# Internal utility - not part of public API
__all__: list[str] = []
