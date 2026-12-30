"""Convert JSON test data into Robot Framework format.

Handles Zephyr, TestRail, and similar JSON exports containing test cases
with steps, expected results, and metadata.
"""

import json
import os
from pathlib import Path
from typing import Any

from importobot import exceptions
from importobot.core.engine import GenericConversionEngine
from importobot.core.source_formats import normalize_export
from importobot.core.suggestions import GenericSuggestionEngine
from importobot.utils.json_utils import load_json_file, process_json_structure
from importobot.utils.logging import get_logger
from importobot.utils.validation import (
    validate_json_dict,
    validate_not_empty,
    validate_safe_path,
    validate_string_content,
    validate_type,
)

logger = get_logger()


class JsonToRobotConverter:
    """Convert JSON test formats into Robot Framework code."""

    def __init__(self) -> None:
        """Initialize converter with default engines."""
        self.conversion_engine = GenericConversionEngine()
        self.suggestion_engine = GenericSuggestionEngine()

    def convert(self, json_input: dict[str, Any] | str) -> str:
        """Convert JSON strings or dictionaries to Robot Framework format."""
        if isinstance(json_input, str):
            return self.convert_json_string(json_input)
        if isinstance(json_input, dict):
            return self.convert_json_data(json_input)
        raise TypeError(
            "JsonToRobotConverter.convert accepts either a JSON string or a dict"
        )

    def convert_json_string(self, json_string: str) -> str:
        """Convert a JSON string directly to Robot Framework format."""
        validate_string_content(json_string)
        validate_not_empty(json_string, "JSON string")

        try:
            json_data = json.loads(json_string.removeprefix("\ufeff"))
        except json.JSONDecodeError as e:
            raise exceptions.ParseError(
                f"Invalid JSON at line {e.lineno}: {e.msg}"
            ) from e

        json_data = process_json_structure(json_data)
        validate_json_dict(json_data)

        try:
            return self.conversion_engine.convert(json_data)
        except Exception as e:
            logger.exception("Error during conversion")
            raise exceptions.ConversionError(
                f"Failed to convert JSON to Robot Framework: {e!s}"
            ) from e

    def convert_json_data(self, json_data: dict[str, Any]) -> str:
        """Convert a JSON dictionary to Robot Framework format."""
        validate_json_dict(json_data)

        try:
            return self.conversion_engine.convert(json_data)
        except Exception as e:
            logger.exception("Error during conversion")
            raise exceptions.ConversionError(
                f"Failed to convert JSON to Robot Framework: {e!s}"
            ) from e

    def convert_file(self, input_file: str, output_file: str) -> dict[str, Any]:
        """Convert a JSON file to Robot Framework format.

        Args:
            input_file: Path to the input JSON file
            output_file: Path to the output Robot Framework file

        Returns:
            Dict with conversion result and metadata.
        """
        convert_file(input_file, output_file)
        return {"success": True, "input_file": input_file, "output_file": output_file}

    def convert_directory(self, input_dir: str, output_dir: str) -> dict[str, Any]:
        """Convert all JSON files in a directory to Robot Framework format.

        Args:
            input_dir: Path to directory containing JSON files
            output_dir: Path to directory for Robot Framework files

        Returns:
            Dict with conversion result and file counts.
        """
        convert_directory(input_dir, output_dir)
        return {"success": True, "input_dir": input_dir, "output_dir": output_dir}


def get_conversion_suggestions(json_data: dict[str, Any]) -> list[str]:
    """Generate suggestions to improve JSON test data for Robot conversion."""
    suggestion_engine = GenericSuggestionEngine()
    return suggestion_engine.get_suggestions(normalize_export(json_data))


def apply_conversion_suggestions(
    json_data: dict[str, Any] | list[Any],
) -> tuple[dict[str, Any] | list[Any], list[dict[str, Any]]]:
    """Apply automatic improvements to JSON test data for Robot Framework."""
    if isinstance(json_data, dict):
        json_data = normalize_export(json_data)
    return GenericSuggestionEngine().apply_suggestions(json_data)


def save_robot_file(content: str, file_path: str) -> None:
    """Save Robot Framework content to a specified file."""
    validate_string_content(content)

    # People name their own files here, so "../x.robot" is resolved, not refused
    validated_path = validate_safe_path(
        str(Path(file_path).resolve()) if file_path else file_path
    )

    with open(validated_path, "w", encoding="utf-8") as f:
        f.write(content)


def reject_same_file(input_file: str, output_file: str) -> None:
    """Refuse an output path that would overwrite the source."""
    if os.path.realpath(input_file) == os.path.realpath(output_file):
        raise exceptions.ValidationError(
            f"Input and output are the same file: {input_file}. "
            "Choose a different output path so the source is not overwritten."
        )


def convert_file(input_file: str, output_file: str) -> None:
    """Convert a single JSON file to Robot Framework format.

    Raises:
        `ValidationError`: If input parameters are invalid.
        `ConversionError`: If the conversion process fails.
        `FileNotFoundError`: If the input file does not exist.
    """
    validate_type(input_file, str, "Input file path")
    validate_type(output_file, str, "Output file path")
    validate_not_empty(input_file, "Input file path")
    validate_not_empty(output_file, "Output file path")
    reject_same_file(input_file, output_file)

    json_data = load_json_file(input_file)
    converter = JsonToRobotConverter()
    robot_content = converter.convert_json_data(json_data)
    save_robot_file(robot_content, output_file)


def convert_multiple_files(input_files: list[str], output_dir: str) -> None:
    """Convert multiple JSON files to Robot Framework files.

    A file that cannot be converted does not stop the others.

    Raises:
        `ConversionError`: After the last file, naming every file that failed.
    """
    validate_type(input_files, list, "Input files")
    validate_type(output_dir, str, "Output directory")
    validate_not_empty(input_files, "Input files list")
    input_files = _reject_output_name_clashes(input_files)

    try:
        os.makedirs(output_dir, exist_ok=True)
    except Exception as e:
        logger.exception("Error creating output directory")
        raise exceptions.FileAccessError(
            f"Could not create output directory: {e!s}"
        ) from e

    outcomes = [(path, _conversion_error(path, output_dir)) for path in input_files]
    failures = [(path, error) for path, error in outcomes if error is not None]
    if failures and len(input_files) == 1:
        raise failures[0][1]
    if failures:
        details = "\n".join(f"  {path}: {error}" for path, error in failures)
        raise exceptions.ConversionError(
            f"Could not convert {len(failures)} of {len(input_files)} files:\n{details}"
        ) from failures[0][1]


def output_filename(input_file: str) -> str:
    """Return the suite filename generated for an input file."""
    return Path(input_file).stem + ".robot"


def _reject_output_name_clashes(input_files: list[str]) -> list[str]:
    """Return the distinct inputs, refusing any that would share an output file.

    Outputs are written flat into one directory, so ``a/login.json`` and
    ``b/login.json`` would overwrite each other. This runs before anything is
    written so a rejected batch leaves no partial results.
    """
    sources: dict[str, dict[str, str]] = {}
    for input_file in input_files:
        by_path = sources.setdefault(output_filename(input_file), {})
        by_path.setdefault(os.path.realpath(input_file), input_file)

    clashes = [
        f"{name}: {', '.join(sorted(by_path.values()))}"
        for name, by_path in sorted(sources.items())
        if len(by_path) > 1
    ]
    if clashes:
        raise exceptions.ValidationError(
            "Several inputs would be written to the same output file. Rename "
            "them or convert them into separate directories. " + "; ".join(clashes)
        )
    return [path for by_path in sources.values() for path in by_path.values()]


def convert_directory(input_dir: str, output_dir: str) -> None:
    """Convert all JSON files within a directory to Robot Framework files."""
    try:
        _validate_directory_args(input_dir, output_dir)
        json_files = _find_json_files_in_directory(input_dir)
    except exceptions.ImportobotError:
        # Re-raise Importobot-specific exceptions
        raise
    except Exception as e:
        logger.exception("Error validating directory arguments")
        raise exceptions.ValidationError(f"Invalid directory arguments: {e!s}") from e

    if not json_files:
        raise exceptions.ValidationError(
            f"No JSON files found in directory: {input_dir}"
        )

    try:
        convert_multiple_files(json_files, output_dir)
    except exceptions.ImportobotError:
        # Re-raise Importobot-specific exceptions
        raise
    except Exception as e:
        logger.exception("Error converting directory")
        raise exceptions.ConversionError(f"Failed to convert directory: {e!s}") from e


def _conversion_error(
    input_file: str, output_dir: str
) -> exceptions.ImportobotError | None:
    """Convert one file of a batch and return what went wrong, if anything."""
    try:
        output_path = Path(output_dir) / output_filename(input_file)
        convert_file(input_file, str(output_path))
    except exceptions.ImportobotError as e:
        return e
    except Exception as e:
        logger.debug("Error converting file %s", input_file, exc_info=True)
        error = exceptions.ConversionError(
            f"Failed to convert file {input_file}: {e!s}"
        )
        error.__cause__ = e
        return error
    return None


def _validate_directory_args(input_dir: str, output_dir: str) -> None:
    """Validate directory conversion arguments."""
    validate_type(input_dir, str, "Input directory")
    validate_type(output_dir, str, "Output directory")


def _find_json_files_in_directory(input_dir: str) -> list[str]:
    """Recursively finds all JSON files within a specified directory."""
    return [
        str(f)
        for f in Path(input_dir).rglob("*")
        if f.is_file() and f.suffix.lower() == ".json" and not is_fetch_record(f)
    ]


def is_fetch_record(path: str | Path) -> bool:
    """Tell whether a file only describes the fetched data saved beside it."""
    path = Path(path)
    name = path.name.removesuffix(".meta.json")
    return name != path.name and path.with_name(f"{name}.json").is_file()


__all__ = [
    "JsonToRobotConverter",
]
