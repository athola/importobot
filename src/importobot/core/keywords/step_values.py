"""Read values from the free-form text of a test step."""

import re

# Labels that also end the previous value when only a space precedes them
_COMMON_LABELS = r"user(?:name)?|pass(?:word)?|e-?mail|url|value|host|port|method"
# Where a labelled value ends: at the next label or at the end of the text
_VALUE_END = (
    r"(?=\s*[,;\n]\s*[A-Za-z_][\w .-]*(?::(?![/\\])|=)"
    rf"|\s+(?:{_COMMON_LABELS})\s*:(?![/\\])|\s*$)"
)
_LABEL = re.compile(r"(?:^|(?<=[\s,;]))[A-Za-z_][\w-]*\s*:(?![/\\])")
_QUOTED = re.compile(r"\"([^\"]+)\"|(?<!\w)'([^']+)'(?!\w)")
_PATHS = (
    # Absolute, or relative with an explicit start
    re.compile(r"(?<![\w.:/\\-])(?:[A-Za-z]:\\|~?/|\.{1,2}/)[^\s,;]+"),
    # A file name with an extension, with or without folders
    re.compile(r"(?<![\w./-])(?:[\w.-]+/)*[\w-][\w.-]*\.[A-Za-z]\w*"),
    re.compile(r"\$\{[\w ]+\}"),
)

# Labels of the text a step expects on a page
PAGE_TEXT_LABELS = ("text", "message", "content", "title", "expected", "verify")


def labelled_value(text: str, *labels: str) -> str:
    """Return the value after the first of the labels, up to the next label.

    Labels are regular expressions and are tried in order.
    """
    for label in labels:
        match = re.search(
            rf"(?<![\w?&-])(?:{label})\s*(?::(?!//)|=)\s*(.+?){_VALUE_END}",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if match:
            return match.group(1).strip()
    return ""


def quoted_value(text: str) -> str:
    """Return the first quoted part of the text."""
    match = _QUOTED.search(text)
    return (match.group(1) or match.group(2)) if match else ""


def plain_value(text: str) -> str:
    """Return the whole text, unless it consists of labelled values."""
    return "" if _LABEL.search(text) else text.strip()


def step_value(text: str, *labels: str) -> str:
    """Return the value a step gives for one of the labels.

    Text without any label is the value itself. So is the value of a single
    label the caller does not know. Anything else returns an empty string, so
    that callers never enter one field's value into another.
    """
    value = labelled_value(text, *labels)
    if value:
        return quoted_value(value) if value[0] in "\"'" else value
    if quoted_value(text):
        return quoted_value(text)
    if plain_value(text):
        return plain_value(text)
    if len(_LABEL.findall(text)) == 1:
        return text.split(":", 1)[1].strip()
    return ""


def find_path(text: str) -> str:
    """Return the first file path in the text."""
    labelled = labelled_value(text, "file ?name", "file", "path")
    if labelled:
        return labelled.split()[0].rstrip(",;")
    for pattern in _PATHS:
        match = pattern.search(text)
        if match:
            return match.group()
    return ""


__all__ = [
    "PAGE_TEXT_LABELS",
    "find_path",
    "labelled_value",
    "plain_value",
    "quoted_value",
    "step_value",
]
