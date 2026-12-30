"""Local filesystem storage backend for Medallion architecture."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, Any

try:  # pragma: no cover - platform specific imports
    import fcntl
except ImportError:  # pragma: no cover - Windows default handling
    fcntl = None  # type: ignore[assignment]

try:  # pragma: no cover - platform specific imports
    import msvcrt
except ImportError:  # pragma: no cover - non-Windows platforms
    msvcrt = None  # type: ignore[assignment]

from importobot.medallion.interfaces.data_models import (
    LayerData,
    LayerMetadata,
    LayerQuery,
)
from importobot.medallion.interfaces.enums import SupportedFormat
from importobot.medallion.storage.base import StorageBackend
from importobot.medallion.utils.query_filters import (
    as_local_time,
    matches_field_filters,
    matches_query_filters,
)
from importobot.utils.logging import get_logger

logger = get_logger()


def _set_file_lock(lock_file: IO[str], *, locked: bool) -> None:
    """Take or release the advisory lock on an open file."""
    if fcntl is not None:  # Unix-like systems
        fcntl.flock(lock_file, fcntl.LOCK_EX if locked else fcntl.LOCK_UN)
    elif msvcrt is not None:  # Windows default handling
        lock_file.seek(0)
        if locked:
            lock_file.write("0")
            lock_file.flush()
            lock_file.seek(0)
        locking = getattr(msvcrt, "locking", None)
        mode = getattr(msvcrt, "LK_LOCK" if locked else "LK_UNLCK", None)
        if locking is not None and mode is not None:
            locking(lock_file.fileno(), mode, 1)


def _is_current_file(lock_file: IO[str], lock_path: Path) -> bool:
    """Check that the open file is still the one found at the path."""
    try:
        return os.path.samestat(os.fstat(lock_file.fileno()), lock_path.stat())
    except OSError:
        return False


@contextmanager
def _exclusive_file_lock(lock_path: Path) -> Generator[None, None, None]:
    """Cross-platform exclusive file lock using advisory locking primitives.

    The lock file is removed while the lock is still held. A process that was
    waiting then holds a lock on a deleted file, which excludes nobody, so it
    checks the path again and starts over.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        with open(lock_path, "a+", encoding="utf-8") as lock_file:
            _set_file_lock(lock_file, locked=True)
            try:
                if not _is_current_file(lock_file, lock_path):
                    continue
                try:
                    yield
                finally:
                    # Windows cannot remove an open file and keeps it instead
                    with suppress(OSError):
                        lock_path.unlink()
                return
            finally:
                _set_file_lock(lock_file, locked=False)


def _require_plain_name(name: str, kind: str) -> str:
    """Return a name that is safe as a single path component."""
    if name in ("", ".", "..") or any(char in name for char in "/\\\0"):
        raise ValueError(f"Invalid {kind}: {name!r}")
    return name


def _write_atomically(path: Path, content: str) -> None:
    """Replace a file in one step so readers never see part of it."""
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _is_layer_folder(path: Path) -> bool:
    """Check that a folder has the structure of a stored layer."""
    return (path / "data").is_dir() and (path / "metadata").is_dir()


def _replace_folder(source: Path, target: Path) -> None:
    """Make the target a copy of the source, or leave it as it was."""
    staging = target.with_name(f".{target.name}.{uuid.uuid4().hex}.new")
    previous = staging.with_suffix(".old")
    try:
        shutil.copytree(source, staging, ignore=shutil.ignore_patterns("*.lock"))
        if target.exists():
            target.rename(previous)
        try:
            staging.rename(target)
        except OSError:
            if previous.exists():
                previous.rename(target)
            raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(previous, ignore_errors=True)


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend implementation."""

    def __init__(self, config: dict[str, Any]) -> None:
        """Initialize the local storage backend.

        Args:
            config: Configuration with 'base_path' and optional settings
        """
        super().__init__(config)
        self.base_path = Path(config.get("base_path", "./medallion_data"))
        self.create_compression = config.get("compression", False)
        self.auto_backup = config.get("auto_backup", False)

        # Create directory structure
        self.base_path.mkdir(parents=True, exist_ok=True)
        for layer in ["bronze", "silver", "gold"]:
            (self.base_path / layer).mkdir(exist_ok=True)
            (self.base_path / layer / "data").mkdir(exist_ok=True)
            (self.base_path / layer / "metadata").mkdir(exist_ok=True)
            (self.base_path / layer / "locks").mkdir(exist_ok=True)

        logger.info("Initialized LocalStorageBackend at %s", self.base_path)

    def _layer_path(self, layer_name: str) -> Path:
        """Return the folder of a layer."""
        return self.base_path / _require_plain_name(layer_name, "layer name")

    def _record_paths(self, layer_name: str, data_id: str) -> tuple[Path, Path]:
        """Return the data and metadata files of a record."""
        layer_path = self._layer_path(layer_name)
        filename = f"{_require_plain_name(data_id, 'data ID')}.json"
        return layer_path / "data" / filename, layer_path / "metadata" / filename

    def store_data(
        self,
        layer_name: str,
        data_id: str,
        data: dict[str, Any],
        metadata: LayerMetadata,
    ) -> bool:
        """Store data in the local filesystem.

        Args:
            layer_name: Name of the layer
            data_id: Unique identifier for the data
            data: The data to store
            metadata: Associated metadata

        Returns:
            True if storage was successful, False otherwise
        """
        try:
            data_file, metadata_file = self._record_paths(layer_name, data_id)
            metadata_dict = {
                "source_path": str(metadata.source_path),
                "layer_name": metadata.layer_name,
                "ingestion_timestamp": metadata.ingestion_timestamp.isoformat(),
                "processing_timestamp": (
                    metadata.processing_timestamp.isoformat()
                    if metadata.processing_timestamp
                    else None
                ),
                "data_hash": metadata.data_hash,
                "version": metadata.version,
                "format_type": metadata.format_type.value,
                "record_count": metadata.record_count,
                "file_size_bytes": metadata.file_size_bytes,
                "processing_duration_ms": metadata.processing_duration_ms,
                "user_id": metadata.user_id,
                "session_id": metadata.session_id,
                "custom_metadata": metadata.custom_metadata,
            }
            # Serialize both before touching either file
            data_json = json.dumps(data, indent=2, default=str, ensure_ascii=False)
            metadata_json = json.dumps(metadata_dict, indent=2, ensure_ascii=False)

            with self._acquire_write_lock(self._layer_path(layer_name), data_id):
                _write_atomically(data_file, data_json)
                _write_atomically(metadata_file, metadata_json)

            logger.debug("Stored data %s in layer %s", data_id, layer_name)
            return True

        except Exception as e:
            logger.error(
                "Failed to store data %s in layer %s: %s", data_id, layer_name, str(e)
            )
            return False

    def retrieve_data(
        self, layer_name: str, data_id: str
    ) -> tuple[dict[str, Any], LayerMetadata] | None:
        """Retrieve specific data from the layer.

        Args:
            layer_name: Name of the layer
            data_id: Unique identifier for the data

        Returns:
            Tuple of (data, metadata) if found, None otherwise
        """
        try:
            data_file, metadata_file = self._record_paths(layer_name, data_id)

            if not data_file.exists() or not metadata_file.exists():
                return None

            # Load data
            with open(data_file, encoding="utf-8") as f:
                data = json.load(f)

            metadata = self._load_metadata_from_file(metadata_file)

            return data, metadata

        except Exception as e:
            logger.error(
                "Failed to retrieve data %s from layer %s: %s",
                data_id,
                layer_name,
                str(e),
            )
            return None

    def query_data(self, layer_name: str, query: LayerQuery) -> LayerData:
        """Query data from the layer based on criteria.

        Args:
            layer_name: Name of the layer
            query: Query specification

        Returns:
            LayerData with matching records
        """
        try:
            layer_path = self._layer_path(layer_name)
            metadata_path = layer_path / "metadata"

            if not metadata_path.exists():
                return self._empty_layer_data(query)

            metadata_files = self._fast_scan_metadata_dir(metadata_path)
            if query.data_ids:
                wanted = set(query.data_ids)
                metadata_files = [
                    item for item in metadata_files if item[0].stem in wanted
                ]
            metadata_files.sort(key=lambda item: item[1], reverse=True)
            matching_items, match_count = self._process_metadata_files(
                metadata_files, layer_path, query
            )

            return self._build_layer_data(matching_items, query, match_count)

        except Exception as e:
            logger.error("Failed to query data from layer %s: %s", layer_name, str(e))
            return self._empty_layer_data(query)

    def _fast_scan_metadata_dir(self, metadata_path: Path) -> list[tuple[Path, float]]:
        """Fast directory scanning using os.scandir (faster than glob).

        Business justification: 2-3x faster than glob() for large directories.
        Returns list of (path, mtime) tuples to avoid re-stating files.
        """
        metadata_files = []
        with os.scandir(metadata_path) as entries:
            for entry in entries:
                if entry.is_file() and entry.name.endswith(".json"):
                    # Another process may delete a record while it is listed
                    with suppress(FileNotFoundError):
                        # Get mtime from DirEntry to avoid extra stat() call
                        mtime = entry.stat().st_mtime
                        metadata_files.append((Path(entry.path), mtime))
        return metadata_files

    def _acquire_write_lock(
        self, layer_path: Path, data_id: str
    ) -> AbstractContextManager[None]:
        """Acquire an exclusive lock for a specific data record."""
        lock_dir = layer_path / "locks"
        lock_dir.mkdir(exist_ok=True)
        lock_path = lock_dir / f"{data_id}.lock"
        return _exclusive_file_lock(lock_path)

    def _empty_layer_data(self, query: LayerQuery) -> LayerData:
        """Create an empty LayerData response."""
        return LayerData(
            records=[],
            metadata=[],
            total_count=0,
            retrieved_count=0,
            query=query,
        )

    def _process_metadata_files(
        self,
        metadata_files: list[tuple[Path, float]],
        layer_path: Path,
        query: LayerQuery,
    ) -> tuple[list[tuple[dict[str, Any], LayerMetadata]], int]:
        """Process metadata files and return matching items with match count.

        Optimized to:
        - Sort files by modification time (most recent first) using cached mtime
        - Load at most offset + limit records from disk while still counting all matches
        """
        matching_items: list[tuple[dict[str, Any], LayerMetadata]] = []
        match_count = 0

        # Calculate how many records we need to materialize for pagination
        if query.limit is None:
            max_needed = len(metadata_files)
        else:
            max_needed = query.offset + query.limit

        for metadata_path, _mtime in metadata_files:
            should_materialize = len(matching_items) < max_needed
            try:
                match_delta, item = self._process_metadata_entry(
                    metadata_path, layer_path, query, should_materialize
                )
            except Exception as error:
                # One damaged record must not hide the others
                logger.warning(
                    "Skipped damaged record %s: %s", metadata_path.name, error
                )
                continue
            match_count += match_delta
            if item is not None:
                matching_items.append(item)

        return matching_items, match_count

    def _process_metadata_entry(
        self,
        metadata_path: Path,
        layer_path: Path,
        query: LayerQuery,
        should_materialize: bool,
    ) -> tuple[int, tuple[dict[str, Any], LayerMetadata] | None]:
        """Return how many records a metadata file adds, and the record if needed."""
        metadata = self._load_metadata_from_file(metadata_path)
        data_id = metadata_path.stem

        if not self._matches_query(data_id, metadata, query):
            return 0, None

        if not should_materialize and not query.filters:
            return 1, None

        data = self._load_data_file(layer_path, data_id)
        if query.filters and not matches_field_filters(data or {}, query):
            return 0, None
        if not should_materialize:
            return 1, None
        if data is None:
            return 1, None

        return 1, (data, metadata)

    def _load_metadata_from_file(self, metadata_file: Path) -> LayerMetadata:
        """Load and parse metadata from a JSON file."""
        with open(metadata_file, encoding="utf-8") as f:
            metadata_dict = json.load(f)

        return LayerMetadata(
            source_path=Path(metadata_dict["source_path"]),
            layer_name=metadata_dict["layer_name"],
            ingestion_timestamp=datetime.fromisoformat(
                metadata_dict["ingestion_timestamp"]
            ),
            processing_timestamp=(
                datetime.fromisoformat(metadata_dict["processing_timestamp"])
                if metadata_dict.get("processing_timestamp")
                else None
            ),
            data_hash=metadata_dict.get("data_hash", ""),
            version=metadata_dict.get("version", "1.0"),
            format_type=SupportedFormat(metadata_dict.get("format_type", "unknown")),
            record_count=metadata_dict.get("record_count", 0),
            file_size_bytes=metadata_dict.get("file_size_bytes", 0),
            processing_duration_ms=metadata_dict.get("processing_duration_ms", 0.0),
            user_id=metadata_dict.get("user_id", "system"),
            session_id=metadata_dict.get("session_id", ""),
            custom_metadata=metadata_dict.get("custom_metadata", {}),
        )

    def _load_data_file(self, layer_path: Path, data_id: str) -> dict[str, Any] | None:
        """Load data from a JSON file."""
        data_file = layer_path / "data" / f"{data_id}.json"
        if data_file.exists():
            with open(data_file, encoding="utf-8") as f:
                return json.load(f)  # type: ignore[no-any-return]
        return None

    def _build_layer_data(
        self,
        matching_items: list[tuple[dict[str, Any], LayerMetadata]],
        query: LayerQuery,
        match_count: int,
    ) -> LayerData:
        """Build the final LayerData response from matching items.

        Note: Items are already sorted by mtime in _process_metadata_files,
        which correlates strongly with ingestion_timestamp. We skip re-sorting
        for performance unless there's a specific need.
        """
        # Items already sorted by modification time in _process_metadata_files
        # This avoids O(n log n) re-sort on large datasets
        total_count = match_count

        start_idx = query.offset
        end_idx = (
            start_idx + query.limit if query.limit is not None else len(matching_items)
        )
        final_items = matching_items[start_idx:end_idx]

        records = [item[0] for item in final_items]
        metadata_list = [item[1] for item in final_items]

        return LayerData(
            records=records,
            metadata=metadata_list,
            total_count=total_count,
            retrieved_count=len(final_items),
            query=query,
        )

    def delete_data(self, layer_name: str, data_id: str) -> bool:
        """Delete data from the layer.

        Args:
            layer_name: Name of the layer
            data_id: Unique identifier for the data

        Returns:
            True if deletion was successful, False otherwise
        """
        try:
            data_file, metadata_file = self._record_paths(layer_name, data_id)

            deleted_any = False
            with self._acquire_write_lock(self._layer_path(layer_name), data_id):
                for path in (data_file, metadata_file):
                    if path.exists():
                        path.unlink()
                        deleted_any = True

            if deleted_any:
                logger.debug("Deleted data %s from layer %s", data_id, layer_name)

            return deleted_any

        except Exception as e:
            logger.error(
                "Failed to delete data %s from layer %s: %s",
                data_id,
                layer_name,
                str(e),
            )
            return False

    def list_data_ids(self, layer_name: str) -> list[str]:
        """List all data IDs in the specified layer.

        Args:
            layer_name: Name of the layer

        Returns:
            List of data IDs
        """
        try:
            layer_path = self._layer_path(layer_name) / "data"
            if not layer_path.exists():
                return []

            data_files = list(layer_path.glob("*.json"))
            return [f.stem for f in data_files]

        except Exception as e:
            logger.error(
                "Failed to list data IDs from layer %s: %s", layer_name, str(e)
            )
            return []

    def get_storage_info(self) -> dict[str, Any]:
        """Get information about the storage backend.

        Returns:
            Dictionary with storage backend information
        """
        info = {
            "backend_type": "local_filesystem",
            "base_path": str(self.base_path),
            "compression": self.create_compression,
            "auto_backup": self.auto_backup,
        }

        # Add layer statistics
        for layer in ["bronze", "silver", "gold"]:
            layer_path = self.base_path / layer
            if layer_path.exists():
                data_count = len(list((layer_path / "data").glob("*.json")))
                info[f"{layer}_data_count"] = data_count

        return info

    def cleanup_old_data(self, layer_name: str, retention_days: int) -> int:
        """Clean up old data based on retention policy.

        Args:
            layer_name: Name of the layer
            retention_days: Number of days to retain data

        Returns:
            Number of items cleaned up
        """
        try:
            cutoff_date = datetime.now() - timedelta(days=retention_days)
            layer_path = self._layer_path(layer_name)
            metadata_path = layer_path / "metadata"

            if not metadata_path.exists():
                return 0

            cleaned_count = 0
            metadata_files = list(metadata_path.glob("*.json"))

            for metadata_file in metadata_files:
                cleaned_count += self._cleanup_metadata_file(
                    metadata_file, layer_name, cutoff_date
                )

            logger.info(
                "Cleaned up %s old items from layer %s", cleaned_count, layer_name
            )
            return cleaned_count

        except Exception as e:
            logger.error(
                "Failed to cleanup old data from layer %s: %s", layer_name, str(e)
            )
            return 0

    def _cleanup_metadata_file(
        self, metadata_file: Path, layer_name: str, cutoff_date: datetime
    ) -> int:
        """Cleanup a single metadata file during retention processing."""
        try:
            with open(metadata_file, encoding="utf-8") as file_handle:
                metadata_dict = json.load(file_handle)

            ingestion_time = datetime.fromisoformat(
                metadata_dict["ingestion_timestamp"]
            )
        except Exception as error:  # pragma: no cover - defensive logging
            logger.warning(
                "Failed to process metadata file %s during cleanup: %s",
                metadata_file,
                error,
            )
            return 0

        if as_local_time(ingestion_time) >= cutoff_date:
            return 0

        data_id = metadata_file.stem
        return 1 if self.delete_data(layer_name, data_id) else 0

    def backup_layer(self, layer_name: str, backup_path: Path) -> bool:
        """Create a backup of the entire layer.

        An earlier backup at the same path is replaced. Any other folder that
        is not empty is left alone.

        Args:
            layer_name: Name of the layer to backup
            backup_path: Path where backup should be stored

        Returns:
            True if backup was successful, False otherwise
        """
        try:
            layer_path = self._layer_path(layer_name)
            if not layer_path.exists():
                logger.warning("Layer %s does not exist, cannot backup", layer_name)
                return False

            replaceable = _is_layer_folder(backup_path) or (
                backup_path.is_dir() and not any(backup_path.iterdir())
            )
            if backup_path.exists() and not replaceable:
                logger.error("%s exists and is not a layer backup", backup_path)
                return False

            backup_path.parent.mkdir(parents=True, exist_ok=True)
            _replace_folder(layer_path, backup_path)

            logger.info(
                "Successfully backed up layer %s to %s", layer_name, backup_path
            )
            return True

        except Exception as e:
            logger.error("Failed to backup layer %s: %s", layer_name, str(e))
            return False

    def restore_layer(self, layer_name: str, backup_path: Path) -> bool:
        """Restore a layer from backup.

        Args:
            layer_name: Name of the layer to restore
            backup_path: Path where backup is stored

        Returns:
            True if restore was successful, False otherwise
        """
        try:
            if not backup_path.exists():
                logger.error("Backup path %s does not exist", backup_path)
                return False

            if not _is_layer_folder(backup_path):
                logger.error("%s is not a layer backup", backup_path)
                return False

            layer_path = self._layer_path(layer_name)
            _replace_folder(backup_path, layer_path)
            (layer_path / "locks").mkdir(exist_ok=True)

            logger.info(
                "Successfully restored layer %s from %s", layer_name, backup_path
            )
            return True

        except Exception as e:
            logger.error("Failed to restore layer %s: %s", layer_name, str(e))
            return False

    def _matches_query(
        self, data_id: str, metadata: LayerMetadata, query: LayerQuery
    ) -> bool:
        """Check if a data item matches the query criteria."""
        # Use shared query filter logic
        return matches_query_filters(data_id, metadata, query)
