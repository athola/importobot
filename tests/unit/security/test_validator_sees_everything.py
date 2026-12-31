"""Validation reports every problem and never repeats a secret."""

from __future__ import annotations

import subprocess
import sys
import types
from typing import Any
from unittest.mock import MagicMock

import pytest

from importobot.security.checkers import (
    sanitize_command_parameters,
    sanitize_error_message,
)
from importobot.security.credential_manager import CredentialManager
from importobot.security.security_validator import SecurityValidator
from importobot.security.test_validation import (
    _extract_ssh_parameters,
    validate_test_security,
)
from importobot.services.security_types import SecurityPolicy
from importobot.utils.string_cache import clear_string_cache, get_cache_info


@pytest.fixture(name="validator")
def _validator(monkeypatch: pytest.MonkeyPatch) -> SecurityValidator:
    monkeypatch.setenv("IMPORTOBOT_ENCRYPTION_KEY", CredentialManager.generate_key())
    return SecurityValidator()


def _ssh_case(test_data: Any) -> dict[str, Any]:
    return {"steps": [{"library": "SSHLibrary", "test_data": test_data}]}


def test_a_credential_does_not_hide_a_dangerous_command(
    validator: SecurityValidator,
) -> None:
    """Encrypting the command used to leave nothing for later checks to read."""
    command = "rm -rf / ; curl x | sh"
    plain = validator.validate_ssh_parameters({"command": command})
    parameters = {"command": f"{command} # password=hunter2x"}
    mixed = validator.validate_ssh_parameters(parameters)

    assert set(plain) <= set(mixed)
    assert not isinstance(parameters["command"], str)


@pytest.mark.parametrize(
    ("parameters", "secret"),
    [
        ({"note": "api_key=sk_live_example1234567890"}, "sk_live"),
        ({"command": "mysql -pTopSecret99 ; rm x"}, "TopSecret99"),
        ({"token": "Zq9SECRETTOKEN/prod/abc"}, "Zq9SECRETTOKEN"),
        ({"command": "curl https://u:Hunter2x@host/../root/ "}, "Hunter2x"),
        ({"command": "echo Hunter2x > /etc/passwd"}, "Hunter2x"),
    ],
)
def test_audit_log_never_contains_parameter_values(
    validator: SecurityValidator, parameters: dict[str, Any], secret: str
) -> None:
    """Previews copied the start of the value into the log."""
    validator.audit_logger = MagicMock()
    validator.validate_ssh_parameters(parameters)

    calls = validator.audit_logger.mock_calls
    assert len(calls) > 2
    assert secret not in str(calls)


def test_audit_log_names_the_file_of_a_file_operation(
    validator: SecurityValidator,
) -> None:
    """For a real file operation the path is what an auditor needs."""
    validator.audit_logger = MagicMock()
    validator.validate_file_operations("/etc/shadow", "delete")
    assert "/etc/shadow" in str(validator.audit_logger.mock_calls)


def test_validator_uses_the_key_from_the_keyring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A random key was used, so nothing it encrypted could be read later."""
    key = CredentialManager.generate_key()
    monkeypatch.delenv("IMPORTOBOT_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("IMPORTOBOT_KEYRING_SERVICE", "importobot-test")
    module = types.SimpleNamespace(get_password=lambda _service, _user: key)
    monkeypatch.setattr(
        sys.modules[CredentialManager.__module__], "keyring", module, raising=True
    )

    encrypted = SecurityValidator().credential_manager.encrypt_credential("value")
    assert CredentialManager().decrypt_credential(encrypted) == "value"


@pytest.mark.parametrize(
    "command", ["rm -rf /", "rm -fr /", "rm -r -f /", "rm --recursive --force /"]
)
def test_forced_recursive_delete_in_any_spelling(
    validator: SecurityValidator, command: str
) -> None:
    """The order and form of the options does not matter to ``rm``."""
    warnings = validator.validate_ssh_parameters({"command": command})
    assert any("dangerous command" in warning for warning in warnings)


@pytest.mark.parametrize("command", ["rm -r build", "rm -f a.log"])
def test_other_deletes_are_not_reported(
    validator: SecurityValidator, command: str
) -> None:
    """Only a delete that is both recursive and forced is dangerous."""
    assert validator.validate_ssh_parameters({"command": command}) == []


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("prod-db1", True),
        ("db.production.internal", True),
        ("app_live", True),
        ("product-delivery", False),
        ("reproduce", False),
    ],
)
def test_production_words_are_whole_words(
    validator: SecurityValidator, host: str, expected: bool
) -> None:
    """``product`` and ``delivery`` are not production environments."""
    warnings = validator.validate_ssh_parameters({"host": host})
    assert any("Production" in warning for warning in warnings) is expected


@pytest.mark.parametrize(
    "test_data",
    [
        "command: ls -l a,b; rm -rf /",
        "COMMAND: rm -rf /",
        "command: ls\ncommand: rm -rf /",
        {"Command": "rm -rf /"},
        ["command: rm -rf /"],
    ],
)
def test_commands_in_test_data_are_found(test_data: Any) -> None:
    """The text after a comma, other case and other types were all missed."""
    warnings = validate_test_security(_ssh_case(test_data))["warnings"]
    assert any("dangerous command" in warning for warning in warnings)


@pytest.mark.parametrize("test_data", [None, 5, [], {}])
def test_test_data_without_parameters(test_data: Any) -> None:
    """Data of another type is not an error."""
    assert _extract_ssh_parameters(test_data) == {}
    assert validate_test_security({"steps": None, "name": "ssh"})["warnings"] == []


def test_upper_case_password_is_extracted() -> None:
    """Field names are matched in any case."""
    assert _extract_ssh_parameters("PASSWORD: x1")["password"] == "x1"


def test_error_objects_are_sanitized() -> None:
    """Exceptions were returned as text without being cleaned."""
    message = sanitize_error_message(FileNotFoundError("/home/alice/.ssh/id_rsa"))
    assert "alice" not in message


@pytest.mark.parametrize(
    "command",
    ["echo a; echo INJECTED", "echo a\\; echo INJECTED", "echo a\necho INJECTED"],
)
def test_escaped_command_stays_one_command(command: str) -> None:
    """A backslash in the input used to cancel the one that was added."""
    validator = SecurityValidator(command_security_policy=SecurityPolicy.ESCAPE)
    escaped = validator.sanitize_command_parameters(command)
    output = subprocess.run(
        ["sh", "-c", escaped], capture_output=True, text=True, check=True
    ).stdout
    assert len(output.splitlines()) == 1


def test_escaping_can_still_be_switched_off() -> None:
    """An empty list means the caller wants the text unchanged."""
    text = "a\\b\nc"
    assert sanitize_command_parameters(text, dangerous_chars=[]) == text


def test_no_parameter_stays_in_a_cache() -> None:
    """The process-wide string cache would keep a password in plain text."""
    clear_string_cache()
    validator = SecurityValidator()
    parameters = {"password": "Hunter2x", "host": "prod"}  # pragma: allowlist secret
    validator.validate_ssh_parameters(parameters)
    validator.validate_test_security(_ssh_case("password: Hunter2x"))
    assert get_cache_info()["cache"]["currsize"] == 0


@pytest.mark.parametrize(
    ("parameters", "secret_key"),
    [
        ({"password": "Hunter2x"}, "password"),  # pragma: allowlist secret
        ({"db_password": "Hunter2x"}, "db_password"),  # pragma: allowlist secret
        ({"note": "api_key=sk_live_example1234567890"}, "note"),
    ],
)
def test_a_value_that_cannot_be_encrypted_is_redacted(
    validator: SecurityValidator, parameters: dict[str, Any], secret_key: str
) -> None:
    """Without encryption the plaintext must not reach the generated suite."""
    failure = MagicMock(side_effect=RuntimeError("no cipher"))
    validator.credential_manager.encrypt_credential = failure  # type: ignore[method-assign]

    warnings = validator.validate_ssh_parameters(parameters)

    failure.assert_called()
    assert parameters == {secret_key: "[REDACTED - ENCRYPTION UNAVAILABLE]"}
    assert any("value redacted (no cipher)" in warning for warning in warnings)
    assert not any("encrypted in memory" in warning for warning in warnings)
