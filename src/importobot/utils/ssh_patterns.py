"""Shared SSH patterns and indicators for consistent detection."""

import tempfile
from pathlib import Path

_TEMP_DIR_INDICATOR = Path(tempfile.gettempdir()).as_posix()
if not _TEMP_DIR_INDICATOR.endswith("/"):
    _TEMP_DIR_INDICATOR = f"{_TEMP_DIR_INDICATOR}/"

# SSH operation indicators
SSH_STRONG_INDICATORS = [
    "ssh",
    "scp",
    "sftp",
    "keyfile:",
    "upload",
    "download",
    "put file",
    "get file",
]

# Remote file path indicators
SSH_FILE_PATH_INDICATORS = [
    "/etc/",
    "/var/",
    "/opt/",
    "/home/",
    "/usr/",
    _TEMP_DIR_INDICATOR,
]
