"""Smoke tests for the benchmark dashboard generator."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.src.importobot_scripts.benchmarks import benchmark_dashboard


def sample_benchmark_payload() -> dict[str, object]:
    """Return results in the layout that the performance benchmark writes."""
    return {
        "timestamp": "2025-01-01 12:00:00",
        "complexity": "medium",
        "conversion_performance": {
            "single_file": {
                "mean": 0.01,
                "std_dev": 0.002,
                "percentile_95": 0.0125,
            },
            "lazy_loading": {
                "performance_improvement_percent": 42.0,
                "cache_effectiveness": "Medium",
                "first_access_cold": {"mean": 0.08},
                "cached_access": {"mean": 0.02},
            },
        },
    }


def test_benchmark_dashboard_generation(tmp_path: Path) -> None:
    """Test benchmark dashboard HTML generation from JSON results."""
    results_path = tmp_path / "run1.json"
    results_path.write_text(json.dumps(sample_benchmark_payload()), encoding="utf-8")
    output_html = tmp_path / "dashboard.html"

    exit_code = benchmark_dashboard.main(
        [
            "--input",
            str(results_path),
            "--output",
            str(output_html),
        ]
    )

    assert exit_code == 0
    content = output_html.read_text(encoding="utf-8")
    assert "Importobot Benchmark Dashboard" in content
    assert "<h2>Single File Conversion</h2>" in content
    assert "12.50 ms" in content
    assert "<h2>Lazy Loading</h2>" in content
    assert "42.00% speedup" in content
