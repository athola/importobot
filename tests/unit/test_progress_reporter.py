"""Tests for progress reporting utilities."""

import logging
from unittest.mock import patch

from importobot.utils.progress_reporter import (
    BatchProgressReporter,
    ProgressReporter,
)


class TestProgressReporter:
    """Test ProgressReporter class."""

    def test_initialization_with_default_logger(self) -> None:
        """Test initialization with default logger."""
        reporter = ProgressReporter()

        assert reporter.operation_name == "operation"
        assert reporter.logger is not None
        assert reporter.total_items == 0
        assert reporter.completed_items == 0
        assert reporter.last_reported_milestone == 0

    def test_initialization_with_custom_logger_and_name(self) -> None:
        """Test initialization with custom logger and operation name."""
        custom_logger = logging.getLogger("custom")
        reporter = ProgressReporter(custom_logger, "custom_operation")

        assert reporter.operation_name == "custom_operation"
        assert reporter.logger == custom_logger

    def test_initialize_with_basic_params(self) -> None:
        """Test initialize method with basic parameters."""
        reporter = ProgressReporter()
        reporter.initialize(100)

        assert reporter.total_items == 100
        assert reporter.completed_items == 0
        assert reporter.last_reported_milestone == 0

    def test_initialize_with_custom_milestone(self) -> None:
        """Test initialize method with custom milestone percentage."""
        reporter = ProgressReporter()
        reporter.initialize(100, milestone_percentage=25)

        assert reporter.milestone_percentage == 25

    def test_initialize_logs_start_message(self) -> None:
        """Test that initialize logs the start message."""
        reporter = ProgressReporter()
        with patch.object(reporter.logger, "info") as mock_info:
            reporter.initialize(50, milestone_percentage=20)

            mock_info.assert_called_once_with("Starting operation: 50 items to process")

    def test_update_single_item(self) -> None:
        """Test update method with single item increment."""
        reporter = ProgressReporter()
        reporter.initialize(10)

        reporter.update(1)

        assert reporter.completed_items == 1

    def test_update_multiple_items(self) -> None:
        """Test update method with multiple item increment."""
        reporter = ProgressReporter()
        reporter.initialize(10)

        reporter.update(3)

        assert reporter.completed_items == 3

    def test_update_progress_reporting_at_milestones(self) -> None:
        """Test that progress is reported at milestone percentages."""
        reporter = ProgressReporter()
        reporter.initialize(100, milestone_percentage=25)

        with patch.object(reporter.logger, "info") as mock_info:
            # Update to 25% (25 items)
            for _ in range(25):
                reporter.update(1)

            # Update to 50% (25 more items)
            for _ in range(25):
                reporter.update(1)

            # Update to 75% (25 more items)
            for _ in range(25):
                reporter.update(1)

            # Update to 100% (25 more items)
            for _ in range(25):
                reporter.update(1)

            progress_calls = [
                call for call in mock_info.call_args_list if "Progress:" in str(call)
            ]
            assert len(progress_calls) == 4  # 25%, 50%, 75%, 100%

    def test_complete_logs_completion_message(self) -> None:
        """Test that complete logs the completion message."""
        reporter = ProgressReporter()
        reporter.initialize(50)
        reporter.update(50)

        with patch.object(reporter.logger, "info") as mock_info:
            reporter.complete()

            mock_info.assert_called_once_with(
                "Completed operation: 50/50 items processed"
            )

    def test_complete_no_message_for_zero_total(self) -> None:
        """Test that complete doesn't log for zero total items."""
        reporter = ProgressReporter()
        reporter.initialize(0)

        with patch.object(reporter.logger, "info") as mock_info:
            reporter.complete()

            mock_info.assert_not_called()


class TestBatchProgressReporter:
    """Test BatchProgressReporter class."""

    def test_initialization_inherits_from_progress_reporter(self) -> None:
        """Test that BatchProgressReporter inherits from ProgressReporter."""
        reporter = BatchProgressReporter()

        assert isinstance(reporter, ProgressReporter)
        assert hasattr(reporter, "batch_threshold")
        assert hasattr(reporter, "batch_interval")

    def test_should_report_batch_progress_large_batch_at_interval(self) -> None:
        """Test should_report_batch_progress for large batch at interval."""
        reporter = BatchProgressReporter()

        # Large batch (100 > threshold), at interval (20 % 20 == 0)
        result = reporter.should_report_batch_progress(100, 20)

        assert result is True

    def test_should_report_batch_progress_small_batch(self) -> None:
        """Test should_report_batch_progress for small batch."""
        reporter = BatchProgressReporter()

        # Small batch (5 < threshold)
        result = reporter.should_report_batch_progress(5, 5)

        assert result is False

    def test_should_report_batch_progress_not_at_interval(self) -> None:
        """Test should_report_batch_progress not at interval."""
        reporter = BatchProgressReporter()

        # Large batch but not at interval (47 % 10 != 0)
        result = reporter.should_report_batch_progress(100, 47)

        assert result is False

    def test_report_batch_progress_logs_message(self) -> None:
        """Test report_batch_progress logs the correct message."""
        reporter = BatchProgressReporter(operation_name="file_processing")

        with patch.object(reporter.logger, "info") as mock_info:
            reporter.report_batch_progress(20, 100)  # 20 % 20 == 0, so it should report

            mock_info.assert_called_once_with("file_processing: 20/100 (20.0%)")

    def test_report_batch_progress_no_message_when_not_should_report(self) -> None:
        """Test report_batch_progress doesn't log when "
        "should_report_batch_progress is False."""
        reporter = BatchProgressReporter()

        with (
            patch.object(reporter, "should_report_batch_progress", return_value=False),
            patch.object(reporter.logger, "info") as mock_info,
        ):
            reporter.report_batch_progress(5, 10)

            mock_info.assert_not_called()
