"""Unified validation utilities for the Importobot project."""

from .core import (
    ValidationContext,
    ValidationError,
    ValidationPipeline,
    merge_validation_results,
    require_valid_input,
    validate_json_dict,
    validate_json_size,
    validate_not_empty,
    validate_string_content,
    validate_type,
)
from .field_validation import FieldValidator
from .path_validation import (
    validate_directory_path,
    validate_file_path,
    validate_safe_path,
)
from .robot_validation import (
    convert_parameters_to_robot_variables,
    escape_evaluated_variables,
    escape_line_breaks,
    format_robot_framework_arguments,
    mark_imported_text,
    sanitize_error_message,
    sanitize_robot_string,
    sanitize_test_name,
    split_keywords,
    to_robot_argument,
    to_single_line,
    unmark_imported_text,
)

__all__ = [
    # Field validation
    "FieldValidator",
    "ValidationContext",
    "ValidationError",
    "ValidationPipeline",
    "convert_parameters_to_robot_variables",
    "escape_evaluated_variables",
    "escape_line_breaks",
    "format_robot_framework_arguments",
    "mark_imported_text",
    "merge_validation_results",
    "require_valid_input",
    "sanitize_error_message",
    # Robot Framework specific
    "sanitize_robot_string",
    "sanitize_test_name",
    "split_keywords",
    "to_robot_argument",
    "to_single_line",
    "unmark_imported_text",
    "validate_directory_path",
    "validate_file_path",
    "validate_json_dict",
    "validate_json_size",
    "validate_not_empty",
    # Path validation
    "validate_safe_path",
    "validate_string_content",
    # Core validation functions
    "validate_type",
]
