"""Keys derived from passphrases, and data that older versions encrypted."""

from __future__ import annotations

import base64
from unittest.mock import patch

import pytest

from importobot.security import credential_manager
from importobot.security.credential_manager import (
    CredentialManager,
    EncryptedCredential,
)

SPACED = "correct horse battery staple keeps the lights on at night"
PUNCTUATED = "it's a long passphrase, with punctuation & more!"
KEY_BYTES = bytes([251, 255] * 16)
SCRYPT_PREFIX = b"importobot-scrypt-1."

# Key, ciphertext and key fingerprint written by the version that hashed
# passphrases once with BLAKE2b.
OLD_PASSPHRASE_DATA = [
    pytest.param(
        "A" * 44,
        b"gAAAAABrM1DkM2NxVRM5_A_v3mHw3xRoqNY-lpQ9Mlc4"  # pragma: allowlist secret
        b"VToH6QsMLoRBQ8Y4T2CUb13_eHm1HN5cKgFas5zTrZhT"  # pragma: allowlist secret
        b"rgUSZKDU2g==",  # pragma: allowlist secret
        "cccd4f32ef2800d4bad475a1844cfa06"  # pragma: allowlist secret
        "7e8861b528108484746f92de40512e7e",  # pragma: allowlist secret
        id="reads as base64",
    ),
    pytest.param(
        SPACED,
        b"gAAAAABrM1Dk0hMW3B6cjVIcm_Lab-55n_kpnTM2toZd"  # pragma: allowlist secret
        b"sTUjo2CJ4UBSWwqeu8x-yMGrKVGDOyywmvaUiDLISkbe"  # pragma: allowlist secret
        b"zkzpsVbyyw==",  # pragma: allowlist secret
        "5c9a428bd139085a079953426850a46b"  # pragma: allowlist secret
        "e7aeddf2c2cea644f82c8a5a93ee4a03",  # pragma: allowlist secret
        id="reads as base64 without its spaces",
    ),
    pytest.param(
        PUNCTUATED,
        b"gAAAAABrM1DkKctLyQRJmRfaOYiegbuZMmYI5NyxS1Xd"  # pragma: allowlist secret
        b"K-VU9zuTuU2DmMNvf-6ZgE83ehMIV3NsLfB0HlJOcQ6Q"  # pragma: allowlist secret
        b"tqX5Lgd1JA==",  # pragma: allowlist secret
        "a650feb7faf6daef1bff570e97d95008"  # pragma: allowlist secret
        "2a16207acad4f2d07d9642c73fbb8523",  # pragma: allowlist secret
        id="not base64",
    ),
    pytest.param(
        "a b" * 20,
        b"gAAAAABrM1DkpXXeJ9Bo8QZ3FFQXP3RKoqBenr068cnm"  # pragma: allowlist secret
        b"k1gfG09DynhqvEzWkbxBeUMK5G1xgzzeUjdxj5pbITC9"  # pragma: allowlist secret
        b"y1cogiqqkg==",  # pragma: allowlist secret
        "e5d2c2f581289f5eca37403c9c22df8e"  # pragma: allowlist secret
        "021904624ffb5828fe4e35687c0628e6",  # pragma: allowlist secret
        id="too short as base64",
    ),
]
OLD_KEY_DATA = [
    pytest.param(
        b"\x01" * 32,
        b"gAAAAABrM1DkjZO8JpvNXu-Dqub9nczUAh3WeLcMq0Gg"  # pragma: allowlist secret
        b"LLqg4wA0NrlDeFjCUdRB8YSi1Lwcd6bkiwDFQUfjK1Q9"  # pragma: allowlist secret
        b"Rzq4em41aA==",  # pragma: allowlist secret
        "f40ceaf86e5776923332b8d8fd3bef84"  # pragma: allowlist secret
        "9cadb19c6996bc272af1f648d9566a4c",  # pragma: allowlist secret
        id="raw bytes",
    ),
    pytest.param(
        base64.urlsafe_b64encode(KEY_BYTES),
        b"gAAAAABrM1DkULPGE3aXhjsgwYqQmTLPV9dFKeQxZ2zi"  # pragma: allowlist secret
        b"e5a-SYOBrUes9atSW8Xf7GhYAW_sQw18L_kP2nDOC2JY"  # pragma: allowlist secret
        b"n3Yzc54_sQ==",  # pragma: allowlist secret
        "5fb9b3457bbfa639fc94993ee98cf1e7"  # pragma: allowlist secret
        "a43b31e3645e53b63463880ec5402a76",  # pragma: allowlist secret
        id="Fernet key",
    ),
    pytest.param(
        base64.b64encode(KEY_BYTES) + b"\n",
        b"gAAAAABrM1DkfQ5pbtuJGHBWy1V0JEvtA21HW6i-mFHb"  # pragma: allowlist secret
        b"TZ2NWi5iMC6pyf3ghZV5NXZRnZyA9PztuzCzrdNIyn0T"  # pragma: allowlist secret
        b"o2dev6mkxA==",  # pragma: allowlist secret
        "5fb9b3457bbfa639fc94993ee98cf1e7"  # pragma: allowlist secret
        "a43b31e3645e53b63463880ec5402a76",  # pragma: allowlist secret
        id="key from openssl",
    ),
]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("A" * 44, "A" * 22 + " " + "A" * 22),
        (SPACED, SPACED.replace(" ", "")),
        (SPACED, SPACED.replace(" ", "!")),
        (
            base64.urlsafe_b64encode(KEY_BYTES).decode().replace("8=", "9="),
            base64.urlsafe_b64encode(KEY_BYTES).decode(),
        ),
    ],
)
def test_different_passphrases_never_share_a_key(first: str, second: str) -> None:
    """Characters that base64 ignores still make a different passphrase."""
    encrypted = CredentialManager(key=first).encrypt_credential("value")
    other = CredentialManager(key=second)
    restored = EncryptedCredential(encrypted.ciphertext, 5, other)

    with pytest.raises(ValueError, match="different manager"):
        other.decrypt_credential(encrypted)
    with pytest.raises(ValueError, match="decryption failed"):
        other.decrypt_credential(restored)


@pytest.mark.parametrize(
    ("key", "ciphertext", "fingerprint"), OLD_PASSPHRASE_DATA + OLD_KEY_DATA
)
def test_old_data_still_decrypts(
    key: str | bytes, ciphertext: bytes, fingerprint: str
) -> None:
    """Stored ciphertext opens with and without its stored fingerprint."""
    manager = CredentialManager(key=key)
    for stored in (None, bytes.fromhex(fingerprint)):
        credential = EncryptedCredential(ciphertext, 14, manager, stored)
        assert credential.reveal() == "stored earlier"


@pytest.mark.parametrize(("key", "_ciphertext", "fingerprint"), OLD_KEY_DATA)
def test_real_keys_are_used_as_they_are(
    key: bytes, _ciphertext: bytes, fingerprint: str
) -> None:
    """A real key gives the same tokens as before and no key derivation."""
    with patch.object(credential_manager.hashlib, "scrypt") as scrypt:
        encrypted = CredentialManager(key=key).encrypt_credential("value")
    scrypt.assert_not_called()
    assert encrypted.ciphertext.startswith(b"gAAAA")
    assert encrypted.key_fingerprint == bytes.fromhex(fingerprint)


def test_passphrase_ciphertext_names_its_format_and_salt() -> None:
    """Two managers use different salts and still read each other's data."""
    first, second = CredentialManager(key=SPACED), CredentialManager(key=SPACED)
    encrypted = first.encrypt_credential("value")
    other = second.encrypt_credential("value")

    assert encrypted.ciphertext.startswith(SCRYPT_PREFIX)
    assert encrypted.ciphertext.split(b".")[1] != other.ciphertext.split(b".")[1]
    assert encrypted.key_fingerprint != other.key_fingerprint
    assert second.decrypt_credential(encrypted) == "value"
    assert first.decrypt_credential(other) == "value"


def test_key_is_derived_once_per_manager() -> None:
    """The derivation is slow on purpose, so it does not run per credential."""
    with patch.object(
        credential_manager.hashlib, "scrypt", wraps=credential_manager.hashlib.scrypt
    ) as scrypt:
        manager = CredentialManager(key=SPACED)
        scrypt.assert_not_called()
        credentials = [manager.encrypt_credential(text) for text in ("one", "two")]
        assert [credential.reveal() for credential in credentials] == ["one", "two"]
    scrypt.assert_called_once()


@pytest.mark.parametrize(
    "broken",
    [
        b"no separator",  # pragma: allowlist secret
        b"c2hvcnQ=.gAAAAnot base64!.gAAAA",  # pragma: allowlist secret
        b"AAAAAAAAAAAAAAAAAAAAAA==.gAAAA",
    ],
)
def test_damaged_passphrase_ciphertext_is_rejected(broken: bytes) -> None:
    """A damaged salt or token gives the usual error."""
    manager = CredentialManager(key=SPACED)
    with pytest.raises(ValueError, match="decryption failed"):
        EncryptedCredential(SCRYPT_PREFIX + broken, 5, manager).reveal()


def test_marked_ciphertext_needs_a_passphrase() -> None:
    """A manager with a real key cannot open data made with a passphrase."""
    encrypted = CredentialManager(key=SPACED).encrypt_credential("value")
    manager = CredentialManager(key=b"\x01" * 32)
    with pytest.raises(ValueError, match="decryption failed"):
        EncryptedCredential(encrypted.ciphertext, 5, manager).reveal()


class FakeKeyring:
    """Keyring that lives in memory."""

    def __init__(self) -> None:
        """Start without passwords."""
        self.passwords: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        """Return a stored password."""
        return self.passwords.get((service, username))

    def set_password(self, service: str, username: str, value: str) -> None:
        """Store a password."""
        self.passwords[(service, username)] = value


@pytest.fixture
def keyring(monkeypatch: pytest.MonkeyPatch) -> FakeKeyring:
    """Replace the system keyring and select it as the key source."""
    fake = FakeKeyring()
    monkeypatch.setattr(credential_manager, "keyring", fake)
    monkeypatch.delenv("IMPORTOBOT_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("IMPORTOBOT_KEYRING_USERNAME", raising=False)
    monkeypatch.setenv("IMPORTOBOT_KEYRING_SERVICE", "svc")
    return fake


def test_passphrase_in_keyring_matches_the_passphrase(keyring: FakeKeyring) -> None:
    """The keyring and a direct argument lead to the same key."""
    returned = CredentialManager.store_key_in_keyring(service="svc", key=SPACED)
    assert keyring.passwords == {("svc", "importobot"): returned}

    encrypted = CredentialManager(key=SPACED).encrypt_credential("value")
    assert CredentialManager().decrypt_credential(encrypted) == "value"


def test_keyring_refuses_long_binary_keys(keyring: FakeKeyring) -> None:
    """A keyring holds text, and changing the bytes would change the key."""
    with pytest.raises(ValueError, match="32 bytes or text"):
        CredentialManager.store_key_in_keyring(service="svc", key=b"\xff" * 48)
    assert keyring.passwords == {}


def test_environment_key_wins_over_the_keyring(
    keyring: FakeKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keyring is only read when the environment has no key."""
    environment_key, keyring_key = b"\x01" * 32, b"\x02" * 32
    CredentialManager.store_key_in_keyring(service="svc", key=keyring_key)
    from_keyring = CredentialManager().encrypt_credential("value")
    monkeypatch.setenv(
        "IMPORTOBOT_ENCRYPTION_KEY", base64.b64encode(environment_key).decode()
    )
    from_environment = CredentialManager().encrypt_credential("value")

    assert CredentialManager(keyring_key).decrypt_credential(from_keyring) == "value"
    assert (
        CredentialManager(environment_key).decrypt_credential(from_environment)
        == "value"
    )
