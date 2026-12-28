"""Read settings from environment variables.

A value that cannot be used is reported by name and replaced by the default, so
a typing error neither stops the program nor goes unnoticed.
"""

from __future__ import annotations

import os

from importobot.utils.logging import get_logger

logger = get_logger()


def int_from_env(var_name: str, default: int, *, minimum: int | None = None) -> int:
    """Return an integer setting, or the default if it is unset or unusable."""
    raw_value = os.getenv(var_name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError:
        logger.warning("Invalid %s=%s; using default %d", var_name, raw_value, default)
        return default
    if minimum is not None and value < minimum:
        logger.warning(
            "%s must be >= %d (received %d); using default %d",
            var_name,
            minimum,
            value,
            default,
        )
        return default
    return value


def float_from_env(var_name: str, default: float) -> float:
    """Return a decimal setting, or the default if it is unset or unusable."""
    raw_value = os.getenv(var_name)
    if raw_value is None:
        return default
    try:
        return float(raw_value)
    except ValueError:
        logger.warning("Invalid %s=%s; using default %s", var_name, raw_value, default)
        return default


def flag_from_env(var_name: str, default: bool = False) -> bool:
    """Return whether a setting is switched on."""
    raw_value = os.getenv(var_name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


__all__ = ["flag_from_env", "float_from_env", "int_from_env"]
