#!/usr/bin/env python3
"""Generate static PNG charts from ASV benchmark results.

This script reads ASV benchmark data and generates static images suitable
for embedding in GitHub wiki pages. It creates trend charts showing
performance across releases and commits.
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import matplotlib

    matplotlib.use("Agg")  # Non-interactive backend

    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False
    print("Warning: matplotlib not available, cannot generate charts")


def load_asv_results(results_dir: Path) -> dict[str, Any]:
    """Load ASV benchmark results from JSON files.

    Args:
        results_dir: Path to .asv/results directory

    Returns:
        Dictionary mapping benchmark names to their results over time
    """
    benchmarks_file = results_dir / "benchmarks.json"
    if not benchmarks_file.exists():
        raise FileNotFoundError(f"No benchmarks.json found at {benchmarks_file}")

    with open(benchmarks_file) as f:
        benchmarks_meta = json.load(f)

    # Find machine results directory
    machine_dirs = [d for d in results_dir.iterdir() if d.is_dir()]
    if not machine_dirs:
        raise FileNotFoundError(f"No machine results found in {results_dir}")

    # Load all result files
    all_results = {}
    for machine_dir in machine_dirs:
        for result_file in machine_dir.glob("*.json"):
            with open(result_file) as f:
                result_data = json.load(f)
                commit_hash = result_data.get("commit_hash", "unknown")
                if commit_hash not in all_results:
                    all_results[commit_hash] = result_data

    return {"metadata": benchmarks_meta, "results": all_results}


def benchmark_series(
    data: dict[str, Any], benchmark: str, param: str | None = None
) -> tuple[list[datetime], list[float]]:
    """Return the commit dates and values of a benchmark, oldest first.

    Args:
        data: ASV results data
        benchmark: Name of the benchmark
        param: Parameter value to pick from a parameterized benchmark
    """
    points = []
    for run in data["results"].values():
        # ASV stores [values, parameter lists, ...] for each benchmark.
        result = run.get("results", {}).get(benchmark)
        if not result or not result[0] or not run.get("date"):
            continue
        index = 0
        if param is not None:
            if param not in result[1][0]:
                continue
            index = result[1][0].index(param)
        if result[0][index] is not None:
            points.append((run["date"], float(result[0][index])))

    points.sort()
    dates = [datetime.fromtimestamp(date / 1000) for date, _ in points]
    return dates, [value for _, value in points]


def save_chart(
    path: Path,
    title: str,
    ylabel: str,
    series: list[tuple[str, tuple[list[datetime], list[float]]]],
) -> bool:
    """Plot the series against the commit date. Return False if all are empty."""
    if not any(values for _, (_, values) in series):
        print(f"Error: no results for {path.name}")
        return False

    fig, ax = plt.subplots(figsize=(12, 6))
    for label, (dates, values) in series:
        if values:
            date_nums = mdates.date2num(dates)  # type: ignore[no-untyped-call]
            ax.plot(date_nums, values, marker="o", label=label)
    ax.set_title(title, fontsize=14, fontweight="bold")
    ax.set_xlabel("Commit Date", fontsize=12)
    ax.set_ylabel(ylabel, fontsize=12)
    ax.legend(loc="best")
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))  # type: ignore[no-untyped-call]
    plt.setp(ax.get_xticklabels(), rotation=45)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Generated: {path}")
    return True


def generate_charts(data: dict[str, Any], output_dir: Path) -> bool:
    """Write all charts. Return False if one of them has no data."""
    suite = "ZephyrConversionSuite"
    dates, memory = benchmark_series(data, f"{suite}.peakmem_convert_large_suite")
    directory = "DirectoryConversionSuite.time_convert_directory"
    charts = [
        save_chart(
            output_dir / "asv-conversion-performance.png",
            "Conversion Performance Across Releases",
            "Time (seconds)",
            [
                (label, benchmark_series(data, f"{suite}.{name}"))
                for label, name in (
                    ("Simple (1 test)", "time_convert_simple_single_test"),
                    ("Moderate (20 tests)", "time_convert_moderate_multiple_tests"),
                    ("Large (100 tests)", "time_convert_large_complex_suite"),
                )
            ],
        ),
        save_chart(
            output_dir / "asv-memory-usage.png",
            "Memory Usage for Large Suite Conversion",
            "Peak Memory (MB)",
            [("Large (100 tests)", (dates, [m / 1024**2 for m in memory]))],
        ),
        save_chart(
            output_dir / "asv-bulk-conversion.png",
            "Bulk Directory Conversion Performance",
            "Time (seconds)",
            [
                (f"{count} files", benchmark_series(data, directory, count))
                for count in ("5", "10", "25")
            ],
        ),
    ]
    return all(charts)


def main() -> int:
    """Generate all ASV benchmark charts."""
    if not MATPLOTLIB_AVAILABLE:
        print("Error: matplotlib is required to generate charts")
        return 1

    project_root = Path(__file__).parents[4]
    results_dir = project_root / ".asv" / "results"
    output_dir = project_root / "wiki" / "images"
    if not results_dir.exists():
        print(f"Error: ASV results not found at {results_dir}")
        print("Run 'uv run asv run' first to generate benchmark data")
        return 1

    output_dir.mkdir(exist_ok=True)
    data = load_asv_results(results_dir)
    print(f"Found {len(data['results'])} commits with benchmark data")
    return 0 if generate_charts(data, output_dir) else 1


if __name__ == "__main__":
    sys.exit(main())
