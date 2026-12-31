#!/usr/bin/env python3
"""
Command Line Interface examples for Importobot.

This script demonstrates how to use Importobot from the command line
and provides examples of integrating it into automated workflows.
"""

import os
import subprocess
import sys
from pathlib import Path

# Get root directory for file paths
current_dir = Path(__file__).parent
root_dir = current_dir.parent.parent.parent

IMPORTOBOT = [sys.executable, "-m", "importobot"]


def run_command(
    command: list[str], cwd: Path | None = None, timeout: int = 60
) -> tuple[int, str, str]:
    """
    Run a command and return exit code, stdout, and stderr.

    Args:
        command: Command and arguments as list
        cwd: Working directory for command
        timeout: Seconds after which the command is stopped

    Returns:
        Tuple of (exit_code, stdout, stderr)
    """
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 1, "", "Command timed out"
    except Exception as e:
        return 1, "", str(e)


def basic_cli_example() -> bool:
    """Show the start of the help text."""
    print("=== Basic CLI Example ===")
    exit_code, stdout, stderr = run_command([*IMPORTOBOT, "--help"], cwd=root_dir)
    print(stdout[:500] if exit_code == 0 else stderr)
    return exit_code == 0


def file_conversion_cli_example() -> bool:
    """Convert one file."""
    print("\n=== File Conversion CLI Example ===")
    input_file = root_dir / "examples" / "json" / "basic_login.json"
    output_file = root_dir / "examples" / "output" / "cli_basic_login.robot"

    exit_code, stdout, stderr = run_command(
        [*IMPORTOBOT, str(input_file), str(output_file)], cwd=root_dir
    )
    print(stdout if exit_code == 0 else stderr)
    if exit_code == 0:
        print(output_file.read_text(encoding="utf-8"))
    return exit_code == 0


def batch_processing_cli_example() -> bool:
    """Convert a directory with one command."""
    print("\n=== Batch Processing CLI Example ===")
    exit_code, stdout, stderr = run_command(
        [
            *IMPORTOBOT,
            "--directory",
            str(root_dir / "examples" / "json"),
            "--output",
            str(root_dir / "examples" / "output" / "batch"),
        ],
        cwd=root_dir,
        timeout=120,
    )
    print(stdout if exit_code == 0 else stderr)
    return exit_code == 0


def pipeline_integration_example() -> bool:
    """Run the example pipeline script and show its report."""
    print("\n=== Pipeline Integration Example ===")

    script = root_dir / "examples" / "pipeline_example.sh"
    if os.name == "nt":
        print(f"Skipped: {script} needs bash")
        return True

    exit_code, stdout, stderr = run_command(
        ["bash", str(script)], cwd=root_dir, timeout=300
    )
    print(stdout)
    if exit_code != 0:
        print(f"Pipeline failed:\n{stderr}")
    return exit_code == 0


def validation_cli_example() -> bool:
    """Show that an export without test cases is rejected."""
    print("\n=== Validation CLI Example ===")

    output_dir = root_dir / "examples" / "output"
    invalid_json = output_dir / "invalid_test.json"
    invalid_json.write_text('{"unexpected": "no test cases here"}', encoding="utf-8")

    exit_code, stdout, stderr = run_command(
        [*IMPORTOBOT, str(invalid_json), str(output_dir / "invalid_test.robot")],
        cwd=root_dir,
    )
    print(stderr or stdout)
    if exit_code == 0:
        print("The invalid file was accepted")
    return exit_code != 0


def main() -> int:
    """Run all CLI examples and fail when one of them does."""
    print("Importobot CLI Examples")
    print("=" * 50)
    (root_dir / "examples" / "output").mkdir(parents=True, exist_ok=True)

    examples = (
        basic_cli_example,
        file_conversion_cli_example,
        batch_processing_cli_example,
        pipeline_integration_example,
        validation_cli_example,
    )
    failed = [example.__name__ for example in examples if not example()]

    print("\n" + "=" * 50)
    print(f"Failed: {', '.join(failed)}" if failed else "CLI examples completed!")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
