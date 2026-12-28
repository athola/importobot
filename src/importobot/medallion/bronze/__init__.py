"""Bronze layer implementation for raw data ingestion.

The Bronze layer is the first layer in the Medallion architecture, responsible for:
- Raw data ingestion with minimal processing
- Format detection and basic validation
- Metadata capture and audit trail creation
- Immutable storage with versioning
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from importobot.medallion.bronze.format_detector import FormatDetector
    from importobot.medallion.bronze.raw_data_processor import RawDataProcessor
    from importobot.medallion.bronze.validation import BronzeValidator

# Loaded on first use: the converter needs two small modules of this package,
# not the ingestion pipeline.
_EXPORTS = {
    "BronzeValidator": "validation",
    "FormatDetector": "format_detector",
    "RawDataProcessor": "raw_data_processor",
}


def __getattr__(name: str) -> Any:
    """Load an exported class on first use."""
    if name in _EXPORTS:
        return getattr(import_module(f"{__name__}.{_EXPORTS[name]}"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BronzeValidator",
    "FormatDetector",
    "RawDataProcessor",
]
