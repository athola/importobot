"""Pytest configuration and shared fixtures for Importobot test suite.

This module provides common configuration and makes shared fixtures available
across all test modules in the Importobot project. It follows pytest best
practices for organizing test utilities and fixtures.
"""

import shutil
import tempfile
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st

from importobot import telemetry
from importobot.core.templates import configure_template_sources

# Import shared fixtures to make them available globally
try:
    # Import helper functions
    from tests.fixtures.format_detection_fixtures import (
        ConfidenceTestScenarios,
        FormatTestDataGenerator,
        FormatTestScenarios,
        all_supported_formats,
        ambiguous_examples,
        complex_format_examples,
        confidence_test_scenarios,
        confidence_thresholds,
        format_complexity_levels,
        format_test_generator,
        format_test_scenarios,
        malformed_examples,
        minimal_format_examples,
        perfect_evidence_scenarios,
        performance_dataset_sizes,
        standard_format_examples,
        validate_confidence_bounds,
        validate_format_detection_result,
        validate_performance_metrics,
        weak_evidence_scenarios,
        zero_evidence_scenarios,
    )

    # Make helper functions available at package level
    __all__ = [
        "ConfidenceTestScenarios",
        # Helper classes
        "FormatTestDataGenerator",
        "FormatTestScenarios",
        "all_supported_formats",
        "ambiguous_examples",
        "benchmark",
        "cleanup_test_files",
        "complex_format_examples",
        "confidence_test_scenarios",
        "confidence_thresholds",
        "format_complexity_levels",
        # New fixtures
        "format_test_generator",
        "format_test_scenarios",
        "malformed_examples",
        "minimal_format_examples",
        "perfect_evidence_scenarios",
        "performance_dataset_sizes",
        "sample_zephyr_json",
        "standard_format_examples",
        "telemetry_events",
        # Original fixtures
        "temp_dir",
        "validate_confidence_bounds",
        # Helper functions
        "validate_format_detection_result",
        "validate_performance_metrics",
        "weak_evidence_scenarios",
        "zero_evidence_scenarios",
    ]
except ImportError:
    # Fixtures module not available, skip imports
    pass


# Hypothesis drops these two wall-clock limits on CI. Dropping them everywhere
# keeps a busy machine from failing tests of what the code does.
settings.register_profile(
    "importobot", deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile("importobot")


@pytest.fixture(scope="session", autouse=True)
def blueprint_cache_outside_the_repository(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[None, None, None]:
    """Keep learned templates out of the working directory."""
    with pytest.MonkeyPatch.context() as patch:
        cache = tmp_path_factory.mktemp("blueprints")
        patch.setenv("IMPORTOBOT_BLUEPRINT_CACHE_DIR", str(cache))
        yield


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for test files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def sample_zephyr_json() -> dict[str, Any]:
    """Sample Zephyr JSON data for testing."""
    return {
        "tests": [
            {
                "name": "Sample Test Case",
                "description": "A sample test case description",
                "steps": [
                    {
                        "action": "Do something",
                        "expectedResult": "Something happens",
                    }
                ],
            }
        ]
    }


@pytest.fixture(autouse=True)
def cleanup_test_files(
    tmp_path: pytest.TempPathFactory,
) -> Generator[Callable[[str], None], None, None]:
    """Automatically clean up any test-generated files after each test.

    This fixture uses isolated temporary directories and proper cleanup tracking
    to prevent tests from leaving behind artifacts.
    """
    _ = tmp_path  # Mark as used to avoid linting warning
    cleanup_files = []

    def register_file_for_cleanup(file_path: str) -> None:
        """Register a file to be cleaned up after the test."""
        cleanup_files.append(Path(file_path))

    yield register_file_for_cleanup

    for file_path in cleanup_files:
        if file_path.exists():
            try:
                if file_path.is_file():
                    file_path.unlink()
                elif file_path.is_dir():
                    shutil.rmtree(file_path)
            except (OSError, PermissionError) as e:
                print(f"Warning: Could not clean up {file_path}: {e}")


@pytest.fixture
def telemetry_events(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[list[tuple[str, Any]], None, None]:
    """Capture telemetry events emitted during a test."""
    monkeypatch.setenv("IMPORTOBOT_ENABLE_TELEMETRY", "1")
    monkeypatch.setenv("IMPORTOBOT_TELEMETRY_MIN_SAMPLE_DELTA", "0")
    monkeypatch.setenv("IMPORTOBOT_TELEMETRY_MIN_INTERVAL_SECONDS", "0")
    telemetry.reset_telemetry_client()
    events = []

    def _exporter(event_name: str, payload: Any) -> None:
        events.append((event_name, payload))

    telemetry.clear_telemetry_exporters()
    telemetry.register_telemetry_exporter(_exporter)

    yield events

    telemetry.reset_telemetry_client()


@pytest.fixture
def benchmark() -> Callable[..., dict[str, Any]]:
    """Provide simple benchmark fixture for performance tests."""

    def _benchmark(func: Callable[[], Any], *, iterations: int = 1) -> dict[str, Any]:
        """Run function and return timing/result information."""
        start = time.thread_time()
        result = None
        for _ in range(iterations):
            result = func()
        elapsed = (time.thread_time() - start) / max(iterations, 1)
        return {"elapsed": elapsed, "result": result}

    return _benchmark


# Additional fixtures and configuration for testing
@pytest.fixture(scope="session")
def test_config() -> dict[str, int | float]:
    """Provide test configuration values."""
    return {
        "timeout": 30,  # Default timeout for tests in seconds
        "retry_count": 3,  # Number of retries for flaky tests
        "performance_multiplier": 1.0,  # Multiplier for performance thresholds
    }


@pytest.fixture(scope="session", autouse=True)
def build_unicode_table() -> None:
    """Build Hypothesis' Unicode table before any test draws text.

    A fresh checkout has no cached table. Building it inside a test under
    coverage takes long enough to fail the "input generation is slow" check.
    """
    st.text(alphabet="a").validate()


@pytest.fixture(autouse=True)
def reset_blueprint_templates() -> Generator[None, None, None]:
    """Drop templates a test registered, since the registry is process-wide."""
    yield
    configure_template_sources([])


@pytest.fixture(autouse=True)
def reset_telemetry() -> None:
    """Start without the client an earlier test enabled for the whole process."""
    telemetry.reset_telemetry_client()


@pytest.fixture(autouse=True)
def configure_timeout(
    request: pytest.FixtureRequest, test_config: dict[str, Any]
) -> None:
    """Automatically apply timeout to all tests."""
    # Set timeout based on test configuration
    timeout = test_config["timeout"]

    # Mark test with timeout if it doesn't already have one
    if "timeout" not in request.node.keywords:
        request.node.add_marker(pytest.mark.timeout(timeout))
