"""The helper scripts do their job, and say so when they cannot."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from importobot_scripts import generate_enterprise_tests, train_bayesian_parameters
from importobot_scripts.benchmarks import benchmark_dashboard, generate_asv_charts
from importobot_scripts.generate_enterprise_tests import _parse_custom_parameters
from importobot_scripts.generate_zephyr_tests import ZephyrTestGenerator


@pytest.mark.parametrize("count", [1, 40, 801])
def test_zephyr_generator_writes_the_requested_number(
    tmp_path: Path, count: int
) -> None:
    """Payload templates contain JSON braces, which used to stop the generator."""
    counts = ZephyrTestGenerator().generate_test_suite(str(tmp_path), count)

    assert sum(counts.values()) == count
    assert len(list(tmp_path.rglob("*.json"))) == count


def test_weights_do_not_come_with_an_empty_distribution() -> None:
    """An empty distribution made the generator ignore --weights and fail."""
    args = argparse.Namespace(distribution=None, weights='{"smoke": 1}', verbose=False)

    assert _parse_custom_parameters(args) == (None, {"smoke": 1})


def _generate(monkeypatch: pytest.MonkeyPatch, output_dir: Path, count: int) -> int:
    arguments = ["generate", "--output-dir", str(output_dir), "--count", str(count)]
    monkeypatch.setattr("sys.argv", arguments)
    return generate_enterprise_tests.main()


def test_enterprise_generator_reports_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """All files are there, so the exit code is 0."""
    assert _generate(monkeypatch, tmp_path, 20) == 0
    assert len(list(tmp_path.rglob("*.json"))) == 20
    assert capsys.readouterr().out == "Successfully generated 20 test cases\n"


def test_enterprise_generator_fails_when_files_are_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The generator logs a failed write and goes on, so the count tells."""
    # A directory with the name of the first file makes that write fail.
    (tmp_path / "regression" / "test_regression_0001.json").mkdir(parents=True)

    assert _generate(monkeypatch, tmp_path, 20) == 1
    output = capsys.readouterr()
    assert "Successfully" not in output.out
    assert "Error: only 19 of 20 test cases were written" in output.err


def test_training_without_data_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    """No data must not end in a recommendation."""
    monkeypatch.setattr(
        train_bayesian_parameters, "load_test_data_for_learning", lambda: []
    )
    assert train_bayesian_parameters.main() == 1


def test_dashboard_shows_the_benchmark_results(tmp_path: Path) -> None:
    """The dashboard reads the keys that the benchmark script writes."""
    results, page = tmp_path / "results.json", tmp_path / "page.html"
    results.write_text(
        json.dumps(
            {
                "complexity": "medium",
                "conversion_performance": {
                    "single_file": {"mean": 0.0123},
                    "lazy_loading": {"cached_access": {"mean": 0.0045}},
                },
            }
        )
    )
    args = ["--input", str(results), "--output", str(page)]

    assert benchmark_dashboard.main(args) == 0
    html = page.read_text()
    assert "<td>12.30 ms</td>" in html
    assert "<td>4.50 ms</td>" in html


def test_dashboard_without_results_fails(tmp_path: Path) -> None:
    """A missing result file must not produce an empty page."""
    page = tmp_path / "page.html"
    args = ["--input", str(tmp_path / "none.json"), "--output", str(page)]

    assert benchmark_dashboard.main(args) == 1
    assert not page.exists()


@pytest.mark.parametrize("content", [None, b"{", b"[]", b"\xff"])
def test_dashboard_names_the_results_it_leaves_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: bytes | None
) -> None:
    """The page is still written, but the exit code says it is incomplete."""
    good, bad, page = (tmp_path / name for name in ("good.json", "bad.json", "page"))
    good.write_text("{}")
    if content is not None:
        bad.write_bytes(content)
    args = ["--input", str(good), str(bad), "--output", str(page)]

    assert benchmark_dashboard.main(args) == 1
    assert str(good) in page.read_text()
    assert str(bad) not in page.read_text()
    assert f"ERROR: {bad} left out: " in capsys.readouterr().err


def _asv_data() -> dict[str, dict[str, object]]:
    suite = "ZephyrConversionSuite."
    single = {
        suite + "time_convert_simple_single_test": [[0.5], []],
        suite + "peakmem_convert_large_suite": [[1024**2], []],
        "DirectoryConversionSuite.time_convert_directory": [
            [1.0, 2.0, None],
            [["5", "10", "25"]],
        ],
    }
    return {
        "results": {
            "b": {"date": 2000, "results": single},
            "a": {"date": 1000, "results": single},
        }
    }


def test_asv_results_are_read_and_drawn(tmp_path: Path) -> None:
    """ASV nests its values in lists, one per parameter."""
    data = _asv_data()
    directory = "DirectoryConversionSuite.time_convert_directory"

    dates, values = generate_asv_charts.benchmark_series(data, directory, "10")
    assert values == [2.0, 2.0]
    assert dates == sorted(dates)
    assert generate_asv_charts.benchmark_series(data, directory, "25") == ([], [])

    assert generate_asv_charts.generate_charts(data, tmp_path)
    assert len(list(tmp_path.glob("*.png"))) == 3


def test_asv_charts_without_results_fail(tmp_path: Path) -> None:
    """Charts without lines must not be published."""
    assert not generate_asv_charts.generate_charts({"results": {}}, tmp_path)
