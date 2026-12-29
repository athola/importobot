"""Sample exports for the analysis scripts, taken from the format detection tests.

The tests are not part of a package, so run the scripts from the repository root.
"""

from typing import Any

from tests.unit.medallion.bronze.test_format_detection_integration import (  # type: ignore[import-untyped]
    TestFormatDetectionIntegration,
)

_tests = TestFormatDetectionIntegration()
_tests.setUp()
TEST_DATA_SAMPLES: dict[str, dict[str, Any]] = _tests.test_data_samples

__all__ = ["TEST_DATA_SAMPLES"]
