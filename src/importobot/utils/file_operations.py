"""Write a test file with suggestions applied, and the suite made from it."""

import json
import os
from typing import Any, cast

from importobot.core import converter
from importobot.utils.json_utils import load_json_file


def process_single_file_with_suggestions(args: Any) -> None:
    """Improve the data of one file, convert it and save both results.

    Nothing is written unless the improved data can be converted.
    """
    base_name = os.path.splitext(args.input)[0]
    robot_filename = args.output_file or f"{base_name}_improved.robot"
    improved_filename = f"{base_name}_improved.json"
    converter.reject_same_file(args.input, robot_filename)

    improved_data, changes_made = converter.apply_conversion_suggestions(
        load_json_file(args.input)
    )
    suite = converter.JsonToRobotConverter().convert_json_data(
        cast(dict[str, Any], improved_data)
    )
    converter.save_robot_file(suite, robot_filename)
    with open(improved_filename, "w", encoding="utf-8") as json_file:
        json.dump(improved_data, json_file, indent=2, ensure_ascii=False)

    print(f"Generated improved JSON file: {improved_filename}")
    if changes_made:
        display_suggestion_changes(changes_made, args)
    print(f"Successfully converted improved JSON to {robot_filename}")


def display_suggestion_changes(changes_made: list[dict[str, Any]], args: Any) -> None:
    """Display detailed changes if any were made."""
    if getattr(args, "no_suggestions", False):
        return

    if changes_made:
        sorted_changes = sorted(
            changes_made,
            key=lambda change: (
                change.get("test_case_index", 0),
                change.get("step_index", 0),
            ),
        )

        print("\nApplied Suggestions:")
        print("=" * 60)
        for index, change in enumerate(sorted_changes, start=1):
            test_case_num = change.get("test_case_index", 0) + 1
            step_num = change.get("step_index", 0) + 1
            field_name = change.get("field", "unknown")

            print(
                f"  {index}. Test Case {test_case_num}, Step {step_num} - {field_name}"
            )
            print(f"     Before: {change.get('original', '')}")
            print(f"     After:  {change.get('improved', '')}")
            print(f"     Reason: {change.get('reason', '')}")
            print()
    else:
        print("\nINFO: No automatic improvements could be applied.")
        print("   The JSON data is already in good shape!")


__all__ = ["display_suggestion_changes", "process_single_file_with_suggestions"]
