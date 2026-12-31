"""
Tests for the interactive demo script helper functions.

This module tests the refactored helper functions from scripts/interactive_demo.py
to ensure proper functionality and TDD compliance.
"""

# ruff: noqa: I001
# pylint: disable=C0411

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from importobot_scripts import interactive_demo
from importobot_scripts.demo_config import DemoConfig
from importobot_scripts.demo_utilities import UserInterface
from importobot_scripts.demo_validation import safe_remove_file
from importobot_scripts.demo_visualization import ChartFactory, VisualizationTheme
from importobot_scripts.interactive_demo import (
    _display_business_challenge,
    _display_business_impact,
)

from importobot.core.keyword_generator import GenericKeywordGenerator


class TestBusinessCaseHelpers:
    """Test business case helper functions."""

    @patch("builtins.print")
    def test_display_business_challenge(self, mock_print: Mock) -> None:
        """Test business challenge display function."""
        metrics = SimpleNamespace(
            test_cases=500, manual_time_per_test_days=1.5, daily_cost_usd=300
        )

        _display_business_challenge(metrics)

        # Verify print was called
        mock_print.assert_called()

        # Get the printed content
        printed_content = mock_print.call_args[0][0]

        # Verify key information is included
        assert "500+" in printed_content
        assert "1.5 days" in printed_content
        assert "$300" in printed_content
        assert "THE CHALLENGE:" in printed_content

    @patch("builtins.print")
    def test_display_business_impact(self, mock_print: Mock) -> None:
        """Test business impact display function."""
        business_metrics = {
            "speed_improvement": 50.0,
            "time_reduction_percent": 98.0,
            "cost_savings_usd": 125000,
            "roi_multiplier": 25.0,
            "manual_time_days": 100,
            "importobot_time_days": 2,
        }

        _display_business_impact(business_metrics)

        # Verify print was called
        mock_print.assert_called()

        # Get the printed content
        printed_content = mock_print.call_args[0][0]

        # Verify key information is included
        assert "50x faster" in printed_content
        assert "98.0% time reduction" in printed_content
        assert "125.0K" in printed_content  # format_large_number includes decimal
        assert "25x ROI" in printed_content
        assert "BUSINESS IMPACT:" in printed_content

    @patch("builtins.print")
    def test_display_business_impact_infinite_values(self, mock_print: Mock) -> None:
        """Test business impact display with infinite values."""
        business_metrics = {
            "speed_improvement": float("inf"),
            "time_reduction_percent": 99.9,
            "cost_savings_usd": 50000,
            "roi_multiplier": float("inf"),
            "manual_time_days": 1000,
            "importobot_time_days": 1,
        }

        _display_business_impact(business_metrics)

        # Get the printed content
        printed_content = mock_print.call_args[0][0]

        # Verify infinite values are handled properly
        assert "Dramatically faster" in printed_content
        assert "Infinite ROI" in printed_content


class TestUtilityHelpers:
    """Test utility helper functions."""

    def test_format_large_number(self) -> None:
        """Test large number formatting."""
        # Create a ChartFactory instance to access _format_large_number

        config = DemoConfig()
        theme = VisualizationTheme(config)
        chart_factory = ChartFactory(theme)

        # Test billions
        assert chart_factory.format_large_number(1500000000) == "1.5B"
        assert chart_factory.format_large_number(2000000000) == "2.0B"

        # Test millions
        assert chart_factory.format_large_number(1500000) == "1.5M"
        assert chart_factory.format_large_number(2000000) == "2.0M"

        # Test thousands
        assert chart_factory.format_large_number(1500) == "1.5K"
        assert chart_factory.format_large_number(2000) == "2.0K"

        # Test smaller numbers
        assert chart_factory.format_large_number(999) == "999"
        assert chart_factory.format_large_number(100) == "100"
        assert chart_factory.format_large_number(0) == "0"

    @patch("pathlib.Path.unlink")
    @patch("pathlib.Path.exists")
    def test_safe_remove_file_success(
        self, mock_exists: Mock, mock_unlink: Mock
    ) -> None:
        """Test successful file removal."""
        mock_exists.return_value = True

        safe_remove_file("/tmp/test_file.txt")

        mock_exists.assert_called_once_with()
        mock_unlink.assert_called_once_with()

    @patch("pathlib.Path.unlink")
    @patch("pathlib.Path.exists")
    def test_safe_remove_file_not_exists(
        self, mock_exists: Mock, mock_unlink: Mock
    ) -> None:
        """Test file removal when file doesn't exist."""
        mock_exists.return_value = False

        safe_remove_file("/tmp/test_file.txt")

        mock_exists.assert_called_once_with()
        mock_unlink.assert_not_called()

    @patch("pathlib.Path.exists")
    def test_safe_remove_file_empty_path(self, mock_exists: Mock) -> None:
        """Test file removal with empty path."""
        safe_remove_file("")

        mock_exists.assert_not_called()

    @patch("pathlib.Path.unlink")
    @patch("pathlib.Path.exists")
    def test_safe_remove_file_permission_error(
        self, mock_exists: Mock, mock_unlink: Mock
    ) -> None:
        """Test file removal with permission error."""
        mock_exists.return_value = True
        mock_unlink.side_effect = PermissionError("Permission denied")

        # Should not raise exception
        safe_remove_file("/tmp/test_file.txt")

        mock_exists.assert_called_once_with()
        mock_unlink.assert_called_once_with()


class TestNewHelperFunctions:
    """Test the new helper functions we created during refactoring."""

    @pytest.mark.parametrize(
        ("command", "keyword"),
        [
            ("echo hello", "Run    echo hello"),
            ("ls -la", "Run    ls -la"),
            ("pwd", "Run    pwd"),
            ("wget http://example.com", "Run Process    wget    http://example.com"),
            ("python script.py", "Run Process    python script.py    shell=True"),
        ],
    )
    def test_command_keyword_decision_logic(self, command: str, keyword: str) -> None:
        """Simple commands use OperatingSystem, longer-running ones use Process."""
        generator = GenericKeywordGenerator().operating_system_generator
        assert generator.generate_command_keyword(command) == keyword


if __name__ == "__main__":
    pytest.main([__file__])


class TestEndOfInput:
    """The demo needs a terminal, but ends cleanly without one."""

    @pytest.mark.parametrize("prompt", ["press_to_continue", "prompt_continue"])
    def test_prompts_treat_it_as_an_interruption(self, prompt: str) -> None:
        """Ctrl+D stops the demo like Ctrl+C."""
        ui = UserInterface(SimpleNamespace(non_interactive=False))
        with patch("builtins.input", side_effect=EOFError):
            with pytest.raises(KeyboardInterrupt):
                getattr(ui, prompt)()

    def test_main_names_the_other_mode(self) -> None:
        """Someone who runs the demo in a script learns what to do."""
        with (
            patch.object(interactive_demo, "_initialize_demo_session"),
            patch.object(
                interactive_demo, "_show_welcome_screen", side_effect=KeyboardInterrupt
            ),
            pytest.raises(SystemExit, match="--non-interactive"),
        ):
            interactive_demo.main()
