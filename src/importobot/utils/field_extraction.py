"""Shared field extraction utilities."""

import json
from typing import Any


def as_text(value: Any) -> str:
    """Return a value inside a list or an object as text."""
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _is_nested(value: Any) -> bool:
    return isinstance(value, dict | list)


def _render(value: Any) -> str:
    """Return a field as text, written the way a tester would.

    The generators read "name: value" pairs, not the notation of Python.
    """
    if isinstance(value, dict):
        return ", ".join(f"{key}: {as_text(item)}" for key, item in value.items())
    if isinstance(value, list) and not any(map(_is_nested, value)):
        return ", ".join(map(as_text, value))
    return as_text(value) if _is_nested(value) else str(value)


def extract_field(data: dict[str, Any], field_names: list[str]) -> str:
    """Extract value from first matching field name.

    Args:
        data: Dictionary to search in
        field_names: List of field names to try in order

    Returns:
        First matching field as text, or empty string if none found. Objects read
        "name: value, name: value" and lists "value, value".
    """
    for field in field_names:
        if data.get(field):
            return _render(data[field])
    return ""


__all__ = ["as_text", "extract_field"]
