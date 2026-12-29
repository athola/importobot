"""Test case security validation utilities.

Provides high-level test case validation that orchestrates
the various security checks for test automation scenarios.
"""

import re
from importlib import import_module
from typing import TYPE_CHECKING, Any, cast

from importobot.services.security_types import SecurityLevel
from importobot.utils.logging import get_logger

if TYPE_CHECKING:  # pragma: no cover - import cycle safe guard for typing only
    from importobot.security.security_validator import SecurityValidator

logger = get_logger()


def _get_security_validator() -> type["SecurityValidator"]:
    """Lazy-load SecurityValidator to avoid import cycles at module import time."""

    module = import_module("importobot.security.security_validator")
    return cast(type["SecurityValidator"], module.SecurityValidator)


def validate_test_security(test_case: dict[str, Any]) -> dict[str, list[str]]:
    """Security validation for test cases.

    Creates a SecurityValidator with standard security level and performs validation.

    Args:
        test_case: Test case dictionary containing steps and test data

    Returns:
        Dictionary with validation results:
        - 'warnings': List of security warnings found
        - 'recommendations': List of security recommendations
        - 'sanitized_errors': List of sanitized error messages

    Note:
        Uses standard security level by default. For custom security levels,
        create a SecurityValidator instance directly with the desired level.
    """
    validator = _get_security_validator()(security_level=SecurityLevel.STANDARD)
    return validator.validate_test_security(test_case)


def _extract_ssh_parameters(test_data: Any) -> dict[str, Any]:
    """Extract SSH parameters from a step's test data.

    Args:
        test_data: Text such as ``host: a, command: ls``, or a mapping or list
            of such texts

    Returns:
        Dictionary of extracted SSH parameters
    """
    if isinstance(test_data, dict):
        test_data = [f"{name}: {value}" for name, value in test_data.items()]
    if isinstance(test_data, (list, tuple)):
        test_data = "\n".join(map(str, test_data))
    if not isinstance(test_data, str):
        return {}

    ssh_params: dict[str, Any] = {}

    parameter_patterns = {
        "password": r"password:\s*([^,\n\s]+)",
        "username": r"username:\s*([^,\n\s]+)",
        "keyfile": r"keyfile:\s*([^,\n\s]+)",
        "host": r"host:\s*([^,\n\s]+)",
        "source_path": r"source:\s*([^,\n]+)",
        "destination_path": r"destination:\s*([^,\n]+)",
        "parameter": r"parameter:\s*([^,\n]+)",
        "logfile": r"logfile:\s*([^,\n]+)",
    }

    for param_name, pattern in parameter_patterns.items():
        match = re.search(pattern, test_data, re.IGNORECASE)
        if match:
            ssh_params[param_name] = match.group(1).strip()

    # A command may contain commas, so everything up to the end of the line
    # belongs to it, and every command in the data has to be checked.
    commands = re.findall(r"command:[ \t]*(.+)", test_data, re.IGNORECASE)
    if commands:
        ssh_params["command"] = "\n".join(command.strip() for command in commands)

    # Ensure password detection includes the value for pattern matching
    if "password:" in test_data.lower() and "password" not in ssh_params:
        ssh_params["password"] = True

    return ssh_params


# Internal utility - not part of public API
__all__: list[str] = []
