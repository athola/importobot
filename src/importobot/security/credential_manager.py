"""Secure credential handling utilities.

Keys and passphrases
--------------------
A Fernet key (32 bytes, raw or in base64) is used as it is. Any longer text is a
passphrase, and scrypt derives the key from it.

scrypt needs a salt that is known again at decryption. Each manager draws a
random one and writes it in front of the ciphertext, together with the version
of the format::

    importobot-scrypt-1.<salt>.<Fernet token>

A salt fixed in the source would keep the ciphertext shorter and need one
derivation in total. It would also give everyone who picks the same passphrase
the same key, so that one table of guesses works against all of them. The price
of a stored salt is one derivation, a fraction of a second and 32 MiB, for each
manager whose data is read. The salt is not secret.

Older versions hashed passphrases once, without a salt, and in part after a
base64 decoder had dropped spaces and punctuation, so different passphrases
could give the same key. That key is still used to read ciphertext without the
prefix, and never to write.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
from dataclasses import dataclass, field
from typing import Any, cast

try:  # Optional dependency provided via the "security" extra
    import keyring
except ImportError:  # pragma: no cover - optional dependency
    keyring = None  # type: ignore[assignment]

from importobot.exceptions import SecurityError
from importobot.utils.logging import get_logger

Fernet: Any | None
InvalidToken: type[Exception]

# SECURITY: Cryptography is now required for secure credential management
try:  # pragma: no cover - should never happen in production
    from cryptography.fernet import Fernet as _CryptographyFernet
    from cryptography.fernet import InvalidToken as _CryptographyInvalidToken

    Fernet = _CryptographyFernet
    InvalidToken = _CryptographyInvalidToken
except ImportError:  # pragma: no cover - required dependency
    Fernet = None

    class _FallbackInvalidToken(Exception):
        """Fallback cryptography error when Fernet is unavailable."""

        pass

    InvalidToken = _FallbackInvalidToken


logger = get_logger()

_SCRYPT_PREFIX = b"importobot-scrypt-1."
_SALT_BYTES = 16


@dataclass
class EncryptedCredential:
    """Container for encrypted credential data."""

    ciphertext: bytes
    length: int
    manager: CredentialManager
    key_fingerprint: bytes | None = field(default=None, repr=False)

    def reveal(self) -> str:
        """Decrypt and return the plaintext credential."""
        return self.manager.decrypt_credential(self)

    def __repr__(self) -> str:  # pragma: no cover - defensive string repr only
        """Return a redacted representation of the credential."""
        return f"EncryptedCredential(length={self.length}, ciphertext=<hidden>)"

    __str__ = __repr__


class CredentialManager:
    """Encrypts and decrypts credentials held in memory."""

    def __init__(self, key: bytes | str | None = None) -> None:
        """Initialize a credential manager using the provided key."""
        self._key_fingerprint: bytes | None = None
        self._key = self._prepare_key(key) or self._load_key()
        # For a passphrase, this cipher only reads data from older versions.
        self._cipher = self._build_cipher(self._key)
        self._salt = os.urandom(_SALT_BYTES)
        self._salted_ciphers: dict[bytes, tuple[Any, bytes]] = {}
        if self._cipher is None:
            raise SecurityError(_ENCRYPTION_ERROR_MESSAGE)

    def encrypt_credential(self, credential: str) -> EncryptedCredential:
        """Encrypt credential text and return container object."""
        if not credential:
            raise ValueError("Credential must be non-empty")
        ciphertext, fingerprint = self._encrypt(credential.encode("utf-8"))
        return EncryptedCredential(
            ciphertext=ciphertext,
            length=len(credential),
            manager=self,
            key_fingerprint=fingerprint,
        )

    def decrypt_credential(self, credential: EncryptedCredential) -> str:
        """Decrypt credential container and return plaintext."""
        cipher, fingerprint, token = self._select_cipher(credential.ciphertext)
        same_key = credential.key_fingerprint == fingerprint
        unmarked_own = credential.manager is self and credential.key_fingerprint is None
        if not same_key and not unmarked_own:
            raise ValueError(
                "EncryptedCredential provided by different manager (decryption failed)"
            )
        try:
            plaintext = cast(bytes, cipher.decrypt(token))
        except InvalidToken as exc:
            raise ValueError("decryption failed") from exc
        return plaintext.decode("utf-8")

    def _encrypt(self, payload: bytes) -> tuple[bytes, bytes]:
        """Encrypt the payload and return it with the fingerprint of the key."""
        # SECURITY: Fail loudly instead of silently degrading to base64
        if self._cipher is None or self._key is None or self._key_fingerprint is None:
            raise SecurityError(_ENCRYPTION_ERROR_MESSAGE)
        if not self._is_passphrase(self._key):
            return cast(bytes, self._cipher.encrypt(payload)), self._key_fingerprint

        cipher, fingerprint = self._salted_cipher(self._key, self._salt)
        salt = base64.urlsafe_b64encode(self._salt)
        return _SCRYPT_PREFIX + salt + b"." + cipher.encrypt(payload), fingerprint

    def _select_cipher(self, ciphertext: bytes) -> tuple[Any, bytes, bytes]:
        """Return the cipher, the key fingerprint and the token for a ciphertext."""
        # SECURITY: Fail loudly instead of silently decrypting base64
        if self._cipher is None or self._key is None or self._key_fingerprint is None:
            raise SecurityError(_DECRYPTION_ERROR_MESSAGE)
        if not ciphertext.startswith(_SCRYPT_PREFIX):
            return self._cipher, self._key_fingerprint, ciphertext

        encoded_salt, _, token = ciphertext[len(_SCRYPT_PREFIX) :].partition(b".")
        salt = self._try_decode_base64(encoded_salt)
        if salt is None or len(salt) != _SALT_BYTES:
            raise ValueError("decryption failed")
        cipher, fingerprint = self._salted_cipher(self._key, salt)
        return cipher, fingerprint, token

    def _salted_cipher(self, passphrase: bytes, salt: bytes) -> tuple[Any, bytes]:
        """Return the cipher and key fingerprint of the passphrase with a salt."""
        if salt not in self._salted_ciphers:
            # Cost settings from the OWASP list for scrypt. They belong to the
            # version in the prefix, so new values need a new prefix.
            derived = hashlib.scrypt(
                passphrase,
                salt=salt,
                n=2**15,
                r=8,
                p=3,
                maxmem=64 * 1024 * 1024,
                dklen=32,
            )
            key = base64.urlsafe_b64encode(derived)
            self._salted_ciphers[salt] = (
                cast(Any, Fernet)(key),
                self._fingerprint_key(key),
            )
        return self._salted_ciphers[salt]

    @staticmethod
    def _prepare_key(provided: bytes | str | None) -> bytes | None:
        """Normalize the provided key into bytes."""
        if provided is None:
            return None
        if isinstance(provided, bytes):
            return provided
        if isinstance(provided, str):
            return provided.strip().encode("utf-8")
        raise TypeError("Encryption key must be bytes, str, or None")

    def _load_key(self) -> bytes | None:
        """Load the encryption key from environment variables."""
        key = os.getenv("IMPORTOBOT_ENCRYPTION_KEY")
        if key:
            return key.encode("utf-8")
        service = os.getenv("IMPORTOBOT_KEYRING_SERVICE")
        if service:
            username = os.getenv("IMPORTOBOT_KEYRING_USERNAME", "importobot")
            if keyring is None:
                logger.warning(
                    "IMPORTOBOT_KEYRING_SERVICE is set but the 'keyring' package is "
                    "missing; install the 'security' extra to enable key retrieval."
                )
            else:
                stored = keyring.get_password(service, username)
                if stored:
                    logger.info(
                        "Loaded encryption key from keyring service %s", service
                    )
                    return stored.encode("utf-8")
                logger.warning(
                    "Keyring service %s has no password for user %s", service, username
                )
        return None

    @classmethod
    def generate_key(cls) -> str:
        """Return a base64 Fernet key suitable for IMPORTOBOT_ENCRYPTION_KEY."""
        return cls._normalized_key_text(None)

    @classmethod
    def store_key_in_keyring(
        cls,
        *,
        service: str,
        username: str = "importobot",
        key: bytes | str | None = None,
        overwrite: bool = False,
    ) -> str:
        """Store a key in the system keyring and return the stored text.

        Without ``key``, a new Fernet key is generated. A passphrase is stored
        as it is, so that it opens the same data as when it is given directly.
        """
        if keyring is None:
            raise SecurityError(
                "System keyring integration requires the 'security' extra. "
                'Install it via `pip install "importobot[security]"`.'
            )
        if not service:
            raise ValueError("Keyring service name must be provided.")
        if not username:
            raise ValueError("Keyring username must be provided.")

        normalized_text = cls._normalized_key_text(key)
        existing = keyring.get_password(service, username)
        if existing and not overwrite:
            raise SecurityError(
                "An encryption key already exists in the keyring. "
                "Pass overwrite=True to rotate it."
            )

        keyring.set_password(service, username, normalized_text)
        logger.info(
            "Stored encryption key in keyring service %s for user %s",
            service,
            username,
        )
        return normalized_text

    def _build_cipher(self, key: bytes | None) -> Any | None:
        """Build the Fernet cipher from the provided key."""
        if Fernet is None or key is None:
            return None

        normalized_key = self._normalize_key(key)
        if normalized_key is None:
            return None
        self._key_fingerprint = self._fingerprint_key(normalized_key)
        try:
            return Fernet(normalized_key)
        except Exception as exc:  # pragma: no cover - invalid key edge cases
            logger.warning(
                "Invalid encryption key provided; strong encryption disabled: %s",
                exc,
            )
            return None

    @staticmethod
    def _normalize_key(key: bytes) -> bytes | None:
        """Turn key material into a Fernet key, or return None if it is too short.

        For a passphrase, this is the key that older versions used. Its lenient
        decoding has to stay as it is, or their data becomes unreadable.
        """
        if len(key) == 32:
            return base64.urlsafe_b64encode(key)

        decoded = CredentialManager._try_decode_base64(key)
        material = key if decoded is None or len(decoded) < 32 else decoded
        if len(material) < 32:
            return None
        if len(material) > 32:
            material = hashlib.blake2b(material, digest_size=32).digest()
        return base64.urlsafe_b64encode(material)

    @staticmethod
    def _is_passphrase(key: bytes) -> bool:
        """Return whether the key is neither 32 bytes nor their base64 form.

        The text has to be exactly what encoding the bytes gives, because the
        decoder also accepts text with other characters in it.
        """
        if len(key) == 32:
            return False
        text = key.strip().translate(bytes.maketrans(b"+/", b"-_"))
        decoded = CredentialManager._try_decode_base64(text)
        return (
            decoded is None
            or len(decoded) != 32
            or base64.urlsafe_b64encode(decoded) != text
        )

    @staticmethod
    def _try_decode_base64(candidate: bytes) -> bytes | None:
        """Attempt to base64-decode the provided key."""
        try:
            return base64.urlsafe_b64decode(candidate)
        except (binascii.Error, ValueError):
            return None

    @staticmethod
    def _fingerprint_key(normalized_key: bytes) -> bytes:
        """Return a stable fingerprint for the active key."""
        decoded = base64.urlsafe_b64decode(normalized_key)
        return hashlib.blake2b(decoded, digest_size=32).digest()

    @classmethod
    def _normalized_key_text(cls, key: bytes | str | None) -> str:
        """Return the key as text for a keyring or an environment variable."""
        raw = os.urandom(32) if key is None else cls._prepare_key(key)

        if raw is None:
            raise ValueError("Encryption key material cannot be empty.")

        normalized = cls._normalize_key(raw)
        if normalized is None:
            raise ValueError(
                "Encryption key must be 32 bytes or a base64-encoded 32-byte string."
            )

        if not cls._is_passphrase(raw):
            return normalized.decode("utf-8")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Encryption key must be 32 bytes or text.") from exc


_ENCRYPTION_ERROR_MESSAGE = (
    "Strong encryption unavailable. Please:\n"
    "1. Install cryptography package: pip install cryptography\n"
    "2. Set IMPORTOBOT_ENCRYPTION_KEY environment variable to a 32-byte key\n"
    "3. Or generate a key with: openssl rand -base64 32\n"
    "\n"
    "For security reasons, credentials cannot be stored with weak encryption."
)


_DECRYPTION_ERROR_MESSAGE = (
    "Strong decryption unavailable. Please:\n"
    "1. Install cryptography package: pip install cryptography\n"
    "2. Set IMPORTOBOT_ENCRYPTION_KEY environment variable to a 32-byte key\n"
    "3. Or generate a key with: openssl rand -base64 32\n"
    "\n"
    "For security reasons, credentials cannot be accessed with weak encryption."
)


__all__ = [
    "CredentialManager",
    "EncryptedCredential",
    "SecurityError",
]
