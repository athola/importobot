"""Storage configuration for Medallion architecture."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from importobot.exceptions import ConfigurationError

__all__ = ["VALID_BACKEND_TYPES", "StorageConfig", "reject_encryption"]

# Valid storage backend types
VALID_BACKEND_TYPES = ["local", "s3", "azure", "gcp"]


def reject_encryption(enabled: Any) -> None:
    """Refuse a request for encrypted storage, which does not exist yet.

    Accepting it would leave records readable that the user believes protected.
    """
    if enabled:
        raise ConfigurationError(
            "encryption_enabled is not supported: importobot stores records as "
            "plain text. Remove the setting and keep the storage folder on an "
            "encrypted disk instead."
        )


@dataclass
class StorageConfig:
    """Configuration for storage backends.

    Raises:
        ConfigurationError: If ``encryption_enabled`` is set to a true value, at
            creation or later.
    """

    backend_type: str = "local"  # Valid types: see VALID_BACKEND_TYPES
    base_path: Path = field(default_factory=lambda: Path("./medallion_data"))

    # Local storage specific
    compression: bool = False
    auto_backup: bool = False
    retention_days: int = 365

    # Cloud storage specific (for future implementations)
    cloud_config: dict[str, Any] = field(default_factory=dict)

    # Performance settings
    cache_size_mb: int = 100
    batch_size: int = 1000

    # Reserved for encrypted storage; see reject_encryption
    encryption_enabled: bool = False
    encryption_key_path: Path | None = None

    # Backup settings
    backup_enabled: bool = True
    backup_interval_hours: int = 24
    backup_retention_days: int = 30

    def __setattr__(self, name: str, value: Any) -> None:
        """Set a field, whether at creation or later."""
        if name == "encryption_enabled":
            reject_encryption(value)
        super().__setattr__(name, value)

    @classmethod
    def require_known(cls, names: Iterable[str]) -> None:
        """Raise ConfigurationError for a name that is not a setting."""
        known = [item.name for item in fields(cls)]
        for name in names:
            if name in known:
                continue
            similar = get_close_matches(str(name), known, n=1)
            hint = f". Did you mean {similar[0]!r}?" if similar else ""
            raise ConfigurationError(f"Unknown storage setting {name!r}{hint}")

    def to_dict(self) -> dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            "backend_type": self.backend_type,
            "base_path": str(self.base_path),
            "compression": self.compression,
            "auto_backup": self.auto_backup,
            "retention_days": self.retention_days,
            "cloud_config": self.cloud_config.copy(),
            "cache_size_mb": self.cache_size_mb,
            "batch_size": self.batch_size,
            "encryption_enabled": self.encryption_enabled,
            "encryption_key_path": (
                str(self.encryption_key_path) if self.encryption_key_path else None
            ),
            "backup_enabled": self.backup_enabled,
            "backup_interval_hours": self.backup_interval_hours,
            "backup_retention_days": self.backup_retention_days,
        }

    @classmethod
    def from_dict(cls, config_dict: dict[str, Any]) -> StorageConfig:
        """Create configuration from dictionary.

        Raises:
            ConfigurationError: If a key is not a setting.
        """
        cls.require_known(config_dict)
        values = dict(config_dict)
        if "base_path" in values:
            values["base_path"] = Path(values["base_path"])
        if "encryption_key_path" in values:
            key_path = values["encryption_key_path"]
            values["encryption_key_path"] = Path(key_path) if key_path else None
        if "cloud_config" in values:
            values["cloud_config"] = values["cloud_config"].copy()
        return cls(**values)

    def validate(self) -> list[str]:
        """Validate the configuration and return any issues."""
        issues = []

        if self.backend_type not in VALID_BACKEND_TYPES:
            issues.append(f"Invalid backend_type: {self.backend_type}")

        if self.retention_days is not None and self.retention_days < 1:
            issues.append(
                f"retention_days must be at least 1, got {self.retention_days}"
            )

        if self.cache_size_mb is not None and self.cache_size_mb < 1:
            issues.append(f"cache_size_mb must be at least 1, got {self.cache_size_mb}")

        if self.batch_size is not None and self.batch_size < 1:
            issues.append(f"batch_size must be at least 1, got {self.batch_size}")

        if self.backup_interval_hours is not None and self.backup_interval_hours < 1:
            issues.append(
                f"backup_interval_hours must be at least 1, got "
                f"{self.backup_interval_hours}"
            )

        if self.backup_retention_days is not None and self.backup_retention_days < 1:
            issues.append(
                f"backup_retention_days must be at least 1, got "
                f"{self.backup_retention_days}"
            )

        if self.encryption_key_path and not self.encryption_key_path.exists():
            issues.append(
                f"encryption_key_path does not exist: {self.encryption_key_path}"
            )

        return issues
