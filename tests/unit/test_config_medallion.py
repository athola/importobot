"""Tests for medallion configuration helpers."""

from collections.abc import Callable
from pathlib import Path

import pytest

from importobot.config import update_medallion_config
from importobot.exceptions import ConfigurationError
from importobot.medallion.storage.config import StorageConfig
from importobot.medallion.storage.local import LocalStorageBackend


def test_update_medallion_config_mutates_known_fields(tmp_path: Path) -> None:
    """Known fields should be applied to the returned StorageConfig."""
    cfg = update_medallion_config(base_path=tmp_path, retention_days=42)

    assert isinstance(cfg, StorageConfig)
    assert cfg.base_path == Path(tmp_path)
    assert cfg.retention_days == 42


def test_update_medallion_config_rejects_invalid_instance() -> None:
    """Passing a non-StorageConfig instance should raise a TypeError."""
    with pytest.raises(TypeError):
        update_medallion_config(config=object())


def test_misspelled_setting_is_rejected(tmp_path: Path) -> None:
    """It used to be dropped, so the default stayed in force unnoticed."""
    config = StorageConfig(base_path=tmp_path)

    with pytest.raises(ConfigurationError) as raised:
        update_medallion_config(config, batch_size=5, retension_days=7)

    assert str(raised.value) == (
        "Unknown storage setting 'retension_days'. Did you mean 'retention_days'?"
    )
    assert config == StorageConfig(base_path=tmp_path)

    with pytest.raises(ConfigurationError, match="Unknown storage setting 'validate'"):
        update_medallion_config(validate=True)
    with pytest.raises(ConfigurationError, match="Unknown storage setting 'nope'"):
        StorageConfig.from_dict({"nope": 1})


@pytest.mark.parametrize(
    "enable",
    [
        lambda: StorageConfig(encryption_enabled=True),
        lambda: StorageConfig.from_dict({"encryption_enabled": True}),
        lambda: update_medallion_config(encryption_enabled=True),
        lambda: LocalStorageBackend({"encryption_enabled": True}),
    ],
)
def test_encryption_that_does_not_exist_cannot_be_enabled(
    enable: Callable[[], object], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The setting was accepted while the records were written as plain text."""
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ConfigurationError, match="stores records as plain text"):
        enable()

    assert not any(tmp_path.iterdir())


def test_settings_survive_a_round_trip(tmp_path: Path) -> None:
    """Every field is read back, with paths as paths."""
    config = StorageConfig(
        backend_type="s3",
        base_path=tmp_path,
        compression=True,
        auto_backup=True,
        retention_days=1,
        cloud_config={"bucket": "b"},
        cache_size_mb=2,
        batch_size=3,
        encryption_key_path=tmp_path / "key",
        backup_enabled=False,
        backup_interval_hours=4,
        backup_retention_days=5,
    )

    assert StorageConfig.from_dict(config.to_dict()) == config


def test_refused_encryption_changes_nothing() -> None:
    """The settings named before it in the same call are not applied either."""
    config = StorageConfig()
    before = config.to_dict()
    with pytest.raises(ConfigurationError, match="plain text"):
        update_medallion_config(config, retention_days=7, encryption_enabled=True)
    assert config.to_dict() == before
