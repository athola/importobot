"""Stored secrets come back unchanged, and are gone once released."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import pytest

from importobot.security import SecurityError
from importobot.security.audit import SecurityAuditLogger
from importobot.security.memory import SecureMemory
from importobot.security.pool import SecureMemoryPool, secure_memory_pool_context
from importobot.security.secure_string import (
    SecureString,
    create_japanese_secure_string,
    create_russian_secure_string,
)
from importobot.security.types import StringEncoding, UnicodeNormalization
from importobot.services.security_types import SecurityLevel
from importobot_enterprise.hsm import InMemoryKeyStore
from importobot_enterprise.siem import SIEMManager

SECRETS = [
    "plain-Secret1",
    "пароль-є",
    "пароль€1",
    "あ¥",
    "e\u0301secret",
    "\u212bkey",
    "\uf900key",
    "密码1",
    "🔑",
]


@pytest.mark.parametrize("secret", SECRETS)
def test_the_value_is_returned_unchanged(secret: str) -> None:
    """A normalised or re-encoded password is a different password."""
    assert SecureString(secret).value == secret
    assert SecureString(secret, detect_encoding=True).value == secret
    store = InMemoryKeyStore()
    store.store_key("k", secret)
    assert store.retrieve_key("k") == secret


def test_normalization_is_applied_when_asked_for() -> None:
    """Callers who compare typed text can still choose a form."""
    composed = SecureString("e\u0301", normalization=UnicodeNormalization.NFC)
    assert composed.value == "é"


def test_digits_are_allowed_in_every_language() -> None:
    """Few passwords have none."""
    assert create_japanese_secure_string("パスワード123").value == "パスワード123"
    assert create_russian_secure_string("привет1").value == "привет1"  # noqa: RUF001


def test_equality_does_not_depend_on_the_encoding() -> None:
    """The same text is the same secret."""
    first = SecureString("пароль", encoding=StringEncoding.KOI8_R)
    second = SecureString("пароль", encoding=StringEncoding.UTF8)
    assert first == second
    assert hash(first) == hash(second)


def _linked_errors(error: BaseException | None) -> list[BaseException]:
    errors: list[BaseException] = []
    while error is not None:
        errors.append(error)
        error = error.__cause__ or error.__context__
    return errors


def test_errors_do_not_carry_the_secret() -> None:
    """A codec error keeps the whole text it failed on."""
    with pytest.raises(SecurityError) as caught:
        SecureString("пароль-secret", encoding=StringEncoding.ASCII)
    for error in _linked_errors(caught.value):
        assert "secret" not in str(vars(error)) + str(error)
        assert not hasattr(error, "object")


def test_the_plaintext_is_not_kept_beside_the_secure_copy() -> None:
    """A ``str`` cannot be overwritten, so no attribute may hold one."""
    secret = SecureString("very-secret-value")
    assert "very-secret-value" not in str(vars(secret))


def test_detected_languages() -> None:
    """The answer used to be "all" for every text."""
    assert SecureString("パスワード").detected_languages() == ["ja"]
    assert SecureString("password").detected_languages() == ["en"]


def test_context_clears_the_pool_it_created() -> None:
    """The documentation promised this; the secret stayed readable."""
    with secure_memory_pool_context() as pool:
        memory = pool.allocate(b"secret")
    assert memory.is_locked()


def test_context_leaves_a_pool_it_was_given() -> None:
    """The caller owns that one."""
    own = SecureMemoryPool()
    with secure_memory_pool_context(own) as pool:
        memory = pool.allocate(b"secret")
    assert memory.reveal() == b"secret"


def test_pool_size_shrinks_with_the_pool() -> None:
    """Removed instances still counted towards the total."""
    pool = SecureMemoryPool()
    pool.allocate(b"secret").zeroize()
    pool.allocate(b"abc")
    assert pool.cleanup_locked() == 1
    stats = pool.get_stats()
    assert (stats["total_bytes"], stats["average_size"]) == (3, 3.0)
    assert stats["peak_usage"] == 9


def test_large_values_are_hashed_once() -> None:
    """Hashing 4 MB took over 20 seconds."""
    start = time.thread_time()
    memory = SecureMemory(b"x" * 4_000_000)
    assert len(memory.reveal()) == 4_000_000
    memory.zeroize()
    assert time.thread_time() - start < 1.0


def test_key_cannot_be_read_while_it_is_replaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reader between the two steps of a rotation met an erased key."""
    store = InMemoryKeyStore()
    store.store_key("k", "old")
    seen: list[Any] = []

    def read() -> None:
        try:
            seen.append(store.retrieve_key("k"))
        except Exception as error:
            seen.append(error)

    reader = threading.Thread(target=read)
    zeroize = SecureString.zeroize

    def zeroize_then_wait(secret: SecureString) -> None:
        zeroize(secret)
        if not reader.is_alive() and not seen:
            reader.start()
            reader.join(timeout=0.2)

    monkeypatch.setattr(SecureString, "zeroize", zeroize_then_wait)
    store.rotate_key("k", "new")
    reader.join(timeout=5)
    assert seen == ["new"]


def test_payload_cannot_replace_the_event_fields() -> None:
    """Otherwise the source of the payload decides what gets logged."""
    events: list[dict[str, Any]] = []

    class _Sink:
        def send_event(self, event: dict[str, Any]) -> None:
            events.append(event)

    manager = SIEMManager([_Sink()])
    manager.emit_security_event(
        "LOGIN_FAILED", {"event_type": "LOGIN_OK", "timestamp": "1999", "user": "a"}
    )
    assert events[0]["event_type"] == "LOGIN_FAILED"
    assert events[0]["timestamp"] != "1999"
    assert events[0]["user"] == "a"


def test_audit_lines_are_marked() -> None:
    """The audit format was only set when no handler existed, which is never."""
    logger = SecurityAuditLogger(SecurityLevel.STANDARD, logger_name="audit.format")
    record = logging.LogRecord("n", logging.INFO, "p", 1, "message", None, None)
    (handler,) = logger.audit_logger.handlers
    assert "SECURITY_AUDIT" in handler.format(record)
