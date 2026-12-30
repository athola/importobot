"""Robot Framework specific validation and formatting utilities."""

import re
import shlex
from pathlib import Path
from typing import Any

from importobot.core.constants import ROBOT_FRAMEWORK_ARGUMENT_SEPARATOR

# Robot Framework reads a suite with str.splitlines(), so each of these ends a line.
_LINE_BREAK = re.compile(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")
# Marks whitespace that came from imported text and would otherwise read as Robot
# Framework syntax. Regexes and strip() treat it as whitespace, so parsing is
# unaffected.
_IMPORTED = "\x1f"
# Stands for a hash in imported text, which starts a comment after a separator.
IMPORTED_HASH = "\ue000"
# A backslash is an escape to Robot Framework but only a character in imported text.
# The exception is the escape that escape_evaluated_variables writes.
_BACKSLASH = re.compile(r"(?<![$@&])\\|\\(?!x7b)")


# Robot Framework evaluates ${{...}} and ${NAME.method()} as Python. Names, numbers
# and attributes are the only forms that cannot run code.
_EVALUATED = re.compile(r"([$@&])\{(?![\w .-]+\})")


def escape_evaluated_variables(text: str) -> str:
    """Escape variable syntax that Robot Framework would evaluate as Python."""
    # Escaping the brace holds even when the text has a backslash before the sigil.
    return _EVALUATED.sub(r"\1\\x7b", text)


def to_single_line(text: str) -> str:
    """Replace line breaks with spaces, for comments and other one-line text."""
    return _LINE_BREAK.sub(" ", text)


def escape_line_breaks(text: str) -> str:
    """Write line breaks as Robot Framework escapes, keeping them in the value."""

    def escape(match: re.Match[str]) -> str:
        char = match.group()
        return "\\n" if char in ("\n", "\r\n") else f"\\u{ord(char):04x}"

    return _LINE_BREAK.sub(escape, text)


def mark_imported_text(text: str) -> str:
    """Prepare imported text for use in a keyword.

    Backslashes are escaped, and line breaks, tabs, repeated spaces and hashes are
    marked for split_keywords to escape. Generators can then copy the text into a
    keyword without knowing about Robot Framework syntax.
    """
    text = _BACKSLASH.sub(r"\\\\", text)
    text = re.sub(r"\r\n?|\n", f"\n{_IMPORTED}", text.strip())
    text = re.sub(r"(?<=[^\S\n]) |\t", lambda match: _IMPORTED + match.group(), text)
    return text.replace("#", IMPORTED_HASH)


def unmark_imported_text(text: str) -> str:
    """Undo mark_imported_text."""
    text = text.replace(_IMPORTED, "").replace(IMPORTED_HASH, "#")
    return text.replace("\\\\", "\\")


def split_shell_words(command: str) -> list[str]:
    """Split an imported command into words the way a shell does.

    Raises:
        ValueError: If a quotation mark is not closed
    """
    words = shlex.split(unmark_imported_text(command))
    return [mark_imported_text(word) for word in words if word.strip()]


def split_keywords(keywords: str) -> list[str]:
    """Split generated keywords into lines, one per keyword.

    Only syntax written by a generator has an effect. What mark_imported_text
    marked belongs to a value and is escaped instead.
    """
    text = keywords.replace(f"\n{_IMPORTED}", "\\n")
    text = text.replace(f"{_IMPORTED} ", "\\ ").replace(f"{_IMPORTED}\t", "\\t")
    text = text.replace(_IMPORTED, " ")
    text = re.sub(rf"(^|\s\s){IMPORTED_HASH}", r"\1\\#", text)
    text = text.replace(IMPORTED_HASH, "#")
    return [escape_line_breaks(line) for line in text.split("\n")]


def to_robot_argument(text: Any) -> str:
    """Return text as one argument, whatever spaces or hashes it contains."""
    return split_keywords(mark_imported_text(sanitize_robot_string(text)))[0]


def sanitize_test_name(text: Any) -> str:
    """Return text as a test name Robot Framework cannot read as anything else."""
    # Two spaces would end the name and start a keyword on the same line.
    name = re.sub(r"\s{2,}|\t", " ", sanitize_robot_string(text))
    name = _BACKSLASH.sub(r"\\\\", name)
    # These start a section, a comment, a pipe-separated row or a continuation.
    if name.startswith(("*", "#", "|", "...")):
        return f"\\{name}"
    return name or "Unnamed Test"


def convert_parameters_to_robot_variables(
    text: str, parameters: list[dict[str, Any]] | None = None
) -> str:
    """Convert parameter placeholders {param} to Robot Framework variables ${param}.

    Args:
        text: Text containing parameter placeholders
        parameters: Optional list of parameter definitions to validate against

    Returns:
        Text with parameters converted to Robot Framework variable syntax

    Examples:
        >>> convert_parameters_to_robot_variables("echo {test_file}")
        'echo ${test_file}'
    """
    if not text:
        return text

    # If parameters is None, treat it as an empty list
    if parameters is None:
        parameters = []

    # Find parameter placeholders in {param} format, but exclude those
    # already in ${param} format
    pattern = r"(?<!\$)\{([^}]+)\}"

    def replace_parameter(match: re.Match[str]) -> str:
        param_name = match.group(1).strip()

        # Avoid converting braces that are immediately adjacent to
        # alphanumeric characters (e.g. "foo{bar}") since they're likely
        # literal braces rather than placeholder syntax.
        if match.start() > 0:
            preceding_char = match.string[match.start() - 1]
            if preceding_char.isalnum() or preceding_char == "_":
                return match.group(0)

        # Only convert if it looks like a valid variable name
        if re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", param_name):
            return f"${{{param_name}}}"
        # Keep original if it doesn't look like a variable
        return match.group(0)

    converted_lines: list[str] = []
    for line in text.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            converted_lines.append(line)
            continue
        converted_lines.append(re.sub(pattern, replace_parameter, line))

    return "\n".join(converted_lines)


def sanitize_robot_string(text: Any) -> str:
    """Sanitize string for Robot Framework output.

    Removes newlines, carriage returns, and trims whitespace
    to prevent Robot Framework syntax errors.

    Args:
        text: Input text to sanitize

    Returns:
        Sanitized string safe for Robot Framework
    """
    if text is None:
        return ""

    # Handle control characters and line endings while preserving intended spacing
    text_str = str(text)
    text_str = to_single_line(text_str)
    # Replace other non-printable control characters with spaces (e.g., form feed)
    text_str = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text_str)
    # Trim leading/trailing whitespace but preserve internal spacing
    return text_str.strip()


def format_robot_framework_arguments(*args: Any) -> str:
    """Format arguments for Robot Framework keyword calls.

    Joins arguments with 4 spaces as per Robot Framework syntax.

    Args:
        *args: Arguments to format

    Returns:
        Formatted argument string

    Examples:
        >>> format_robot_framework_arguments("Run Process", "echo", "hello")
        'Run Process    echo    hello'
    """
    # Convert all arguments to strings and filter out empty ones
    string_args = [
        str(arg).strip() for arg in args if arg is not None and str(arg).strip()
    ]
    return ROBOT_FRAMEWORK_ARGUMENT_SEPARATOR.join(string_args)


def sanitize_error_message(message: str, file_path: str | None = None) -> str:
    """Sanitize error messages to prevent information disclosure.

    Args:
        message: Original error message
        file_path: Optional file path to sanitize from message

    Returns:
        Sanitized error message
    """
    if not message:
        return "An error occurred"

    sanitized = message

    # Remove full paths, keep only filename
    if file_path:
        filename = Path(file_path).name
        sanitized = sanitized.replace(file_path, f"'{filename}'")

    # Remove system information patterns
    patterns_to_remove = [
        r"[\\/]home[\\/][^\s]*",  # Home directories
        r"[\\/]usr[\\/][^\s]*",  # System directories
        r"[\\/]tmp[\\/][^\s]*",  # Temp directories
        r"C:\\[^\s]*",  # Windows paths
    ]

    for pattern in patterns_to_remove:
        sanitized = re.sub(pattern, "[REDACTED]", sanitized, flags=re.IGNORECASE)

    return sanitized
