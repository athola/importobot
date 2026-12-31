"""Shared utilities for generating step comments in keyword generators."""

from typing import Any

from importobot.utils.step_processing import (
    extract_step_information,
    format_step_comments,
)


def generate_step_comments(step: dict[str, Any]) -> list[str]:
    """Return the comment lines that show what a step said in the source."""
    return format_step_comments(*extract_step_information(step))


__all__ = ["generate_step_comments"]
