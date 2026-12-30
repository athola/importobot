"""Unit tests for file operations utilities."""

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from importobot import exceptions
from importobot.utils.file_operations import display_suggestion_changes
from importobot.utils.json_utils import load_json_file


class TestLoadJsonFile:
    """Tests for load_json_file function."""

    def test_loads_valid_json_file(self) -> None:
        """Test loading a valid JSON file."""
        test_data = {"key": "value", "number": 42}

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            temp_filename = f.name

        try:
            result = load_json_file(temp_filename)
            assert result == test_data
        finally:
            os.unlink(temp_filename)

    def test_load_json_file_single_test_case_array_unwraps(self) -> None:
        """Arrays with a single test case are unwrapped to a dictionary."""
        test_data = [{"name": "Login flow", "steps": []}]

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            temp_filename = f.name

        try:
            result = load_json_file(temp_filename)
            assert result == test_data[0]
        finally:
            os.unlink(temp_filename)

    def test_load_json_file_multiple_test_cases_array_wraps(self) -> None:
        """Arrays with multiple test cases are wrapped for downstream parsing."""
        test_data = [
            {"name": "Login flow", "steps": []},
            {"name": "Logout flow", "steps": []},
        ]

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(test_data, f)
            temp_filename = f.name

        try:
            result = load_json_file(temp_filename)
            assert result == {"testCases": test_data}
        finally:
            os.unlink(temp_filename)

    def test_load_json_file_empty_path_raises_error(self) -> None:
        """User gets clear error message when no file path provided."""
        with pytest.raises(ValueError, match="File path cannot be empty or None"):
            load_json_file("")

        with pytest.raises(ValueError, match="File path cannot be empty or None"):
            load_json_file(None)

    def test_load_json_file_missing_file_gives_clear_error(
        self, tmp_path: Path
    ) -> None:
        """User gets clear error message when file doesn't exist."""
        non_existent_file = tmp_path / "non_existent_file.json"
        with pytest.raises(
            exceptions.FileNotFound,
            match=rf"Could not find JSON file: {re.escape(str(non_existent_file))}",
        ) as error:
            load_json_file(str(non_existent_file))
        assert isinstance(error.value, FileNotFoundError)

    def test_load_json_file_corrupted_json_gives_helpful_error(self) -> None:
        """User gets helpful error message when JSON file is corrupted."""
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            f.write("{ invalid json content")
            temp_filename = f.name

        try:
            with pytest.raises(
                json.JSONDecodeError,
                match=r"JSON file appears to be corrupted at line \d+, column \d+",
            ):
                load_json_file(temp_filename)
        finally:
            os.unlink(temp_filename)


class TestDisplaySuggestionChanges:
    """Tests for display_suggestion_changes function."""

    def test_displays_changes_sorted_by_indices(self, capsys: Any) -> None:
        """Test that changes are displayed sorted by test case and step index."""
        changes_made = [
            {
                "test_case_index": 1,
                "step_index": 2,
                "field": "testData",
                "original": "old value 2",
                "improved": "new value 2",
                "reason": "Improved formatting",
            },
            {
                "test_case_index": 0,
                "step_index": 1,
                "field": "description",
                "original": "old value 1",
                "improved": "new value 1",
                "reason": "Better clarity",
            },
        ]

        mock_args = Mock()
        mock_args.no_suggestions = False

        display_suggestion_changes(changes_made, mock_args)

        captured = capsys.readouterr()

        # Check that changes are displayed in sorted order
        assert "Applied Suggestions:" in captured.out
        # Both changes should be present in the output
        assert "Test Case 1, Step 2 - description" in captured.out  # (0,1) change
        assert "Test Case 2, Step 3 - testData" in captured.out  # (1,2) change
        # Check that the sorting worked by verifying first change appears before second
        output = captured.out
        pos1 = output.find("Test Case 1, Step 2")
        pos2 = output.find("Test Case 2, Step 3")
        assert pos1 < pos2, "Changes should be sorted by test case and step index"

    def test_displays_no_changes_message(self, capsys: Any) -> None:
        """Test display when no changes were made."""
        mock_args = Mock()
        mock_args.no_suggestions = False

        display_suggestion_changes([], mock_args)

        captured = capsys.readouterr()
        assert "INFO: No automatic improvements could be applied." in captured.out
        assert "The JSON data is already in good shape!" in captured.out

    def test_respects_no_suggestions_flag(self, capsys: Any) -> None:
        """Test that no output is shown when no_suggestions flag is True."""
        mock_args = Mock()
        mock_args.no_suggestions = True

        display_suggestion_changes([], mock_args)

        captured = capsys.readouterr()
        assert captured.out.strip() == ""
