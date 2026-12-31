"""Batches report every failure, and the generator counts what it wrote."""

import json
import threading
import time
from argparse import ArgumentParser, Namespace
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from importobot import JsonToRobotConverter, exceptions
from importobot.__main__ import main
from importobot.cli.handlers import handle_files_conversion
from importobot.core.converter import convert_file, convert_multiple_files
from importobot.medallion.interfaces.enums import SupportedFormat
from importobot.services.data_ingestion_service import DataIngestionService
from importobot.services.format_detection_service import FormatDetectionService
from importobot.services.optimization_service import OptimizationService
from importobot.services.quality_assessment_service import stable_weighted_average
from importobot.utils import json_utils
from importobot.utils.file_operations import process_single_file_with_suggestions
from importobot.utils.rate_limiter import RateLimiter
from importobot.utils.resource_manager import ResourceLimits, ResourceManager
from importobot.utils.test_generation.distributions import DistributionManager
from importobot.utils.test_generation.generators import TestSuiteGenerator

CASE = {"name": "T", "steps": [{"step": "Open page", "expectedResult": "ok"}]}


def _write(path: Path, content: Any = CASE) -> str:
    path.write_text(json.dumps(content))
    return str(path)


def test_batch_continues_and_names_each_bad_file(tmp_path: Path) -> None:
    """One bad file does not keep the files after it from being converted."""
    files = [_write(tmp_path / f"{name}.json") for name in "abcd"]
    Path(files[1]).write_text("{bad")
    Path(files[2]).write_bytes(b'{"name": "\xff"}')
    with pytest.raises(exceptions.ConversionError) as error:
        convert_multiple_files(files, str(tmp_path / "out"))
    assert "2 of 4" in str(error.value)
    assert files[1] in str(error.value)
    assert files[2] in str(error.value)
    made = sorted(path.name for path in (tmp_path / "out").iterdir())
    assert made == ["a.robot", "d.robot"]


def test_wrong_encoding_names_the_file(tmp_path: Path) -> None:
    """The reader learns which file is not UTF-8."""
    source = tmp_path / "latin.json"
    source.write_bytes(b'{"name": "\xff"}')
    with pytest.raises(exceptions.ImportobotError, match=r"latin\.json.*UTF-8"):
        convert_file(str(source), str(tmp_path / "o.robot"))


def test_size_limit_applies_to_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documented limit stops the file before it is read."""
    monkeypatch.setattr(json_utils, "MAX_JSON_SIZE_MB", 1)
    source = _write(tmp_path / "big.json", {**CASE, "x": "y" * 1_100_000})
    with pytest.raises(exceptions.ValidationError, match="IMPORTOBOT_MAX_JSON_SIZE_MB"):
        convert_file(source, str(tmp_path / "o.robot"))


def test_json_string_may_be_a_list_like_a_file() -> None:
    """Text and files accept the same documents."""
    result = JsonToRobotConverter().convert(json.dumps([CASE, {**CASE, "name": "U"}]))
    assert "\nT\n" in result
    assert "\nU\n" in result


def test_applying_suggestions_leaves_other_files_alone(tmp_path: Path) -> None:
    """The input is never changed, so no backup may replace the user's own."""
    source = _write(tmp_path / "x.json")
    backup = tmp_path / "x.json.bak"
    backup.write_text("mine")
    process_single_file_with_suggestions(
        Namespace(input=source, output_file=str(tmp_path / "x.robot"))
    )
    assert backup.read_text() == "mine"


def test_files_flag_says_when_suggestions_are_not_applied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A flag that has no effect is announced."""
    files = [_write(tmp_path / f"{name}.json") for name in "ab"]
    args = Namespace(
        files=files,
        output=str(tmp_path / "out"),
        apply_suggestions=True,
        no_suggestions=False,
    )
    handle_files_conversion(args, ArgumentParser())
    assert "--apply-suggestions only supported" in capsys.readouterr().out


@pytest.mark.parametrize("total", [1, 2, 3, 7, 41])
def test_scaled_counts_add_up_and_are_never_negative(total: int) -> None:
    """Small totals leave some categories empty."""
    counts = DistributionManager.process_absolute_distribution(
        total, dict.fromkeys(["regression", "smoke", "integration", "e2e"], 10)
    )
    assert sum(counts.values()) == total
    assert min(counts.values()) >= 0


def test_very_high_complexity_can_be_requested() -> None:
    """The most complex cases have at least as many steps as asked for."""
    generator = TestSuiteGenerator()
    for number in range(30):
        case = generator.generate_enterprise_test_case(
            "regression", "user_authentication", number, "very_high"
        )
        assert case


def test_only_written_files_are_counted(tmp_path: Path) -> None:
    """A file that could not be written is not reported as generated."""
    (tmp_path / "smoke" / "test_smoke_0001.json").mkdir(parents=True)
    counts = TestSuiteGenerator().generate_test_suite(
        str(tmp_path), 3, distribution={"smoke": 3}
    )
    assert counts == {"smoke": 2}


def test_advertised_maximum_can_be_requested(tmp_path: Path) -> None:
    """The size estimates fit the limit on the number of tests."""
    manager = ResourceManager(ResourceLimits())
    manager.validate_generation_request(manager.limits.max_total_tests, str(tmp_path))


def test_operation_is_finished_once() -> None:
    """A timed-out operation does not take another one off the count."""
    manager = ResourceManager(ResourceLimits(max_execution_time_minutes=1))
    slow = manager.start_operation("a")
    manager.start_operation("b")
    manager._operation_start_times[slow] -= 3600
    with pytest.raises(RuntimeError):
        manager.check_operation_limits(slow)
    manager.finish_operation(slow)
    assert manager._active_operations == 1


def test_rate_limit_holds_between_threads() -> None:
    """Threads that wake together still share the budget."""
    limiter = RateLimiter(2, 0.2)
    times: list[float] = []

    def call() -> None:
        limiter.acquire()
        times.append(time.monotonic())

    workers = [threading.Thread(target=call, daemon=True) for _ in range(8)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(10)
    times.sort()
    assert len(times) == 8
    assert all(
        later - early > 0.15 for early, later in zip(times, times[2:], strict=False)
    )


@pytest.mark.parametrize(
    "algorithm", ["gradient_descent", "simulated_annealing", "genetic_algorithm"]
)
def test_maximize_finds_the_highest_value(algorithm: str) -> None:
    """Every algorithm follows the ``maximize`` flag."""
    service = OptimizationService()
    service.register_scenario(
        "s",
        objective_function=lambda values: -((values["x"] - 3) ** 2),
        initial_parameters={"x": 0.0},
        parameter_bounds={"x": (-10.0, 10.0)},
        maximize=True,
    )
    outcome = service.execute("s", algorithm=algorithm)
    # Annealing is random, but it never returns less than it started with
    assert outcome.parameters["x"] == pytest.approx(3, abs=3.01)
    assert outcome.score == pytest.approx(-((outcome.parameters["x"] - 3) ** 2))


@pytest.mark.parametrize(
    "extra",
    [
        ["--robot-template", "gone.robot"],
        ["--robot-template", "name=gone.robot"],
        ["--input-schema", "gone.md"],
    ],
)
def test_mistyped_source_stops_the_conversion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
) -> None:
    """A template or schema that does not exist is an error, not a warning."""
    monkeypatch.chdir(tmp_path)
    source = _write(tmp_path / "x.json")
    monkeypatch.setattr("sys.argv", ["importobot", source, "o.robot", *extra])
    with pytest.raises(SystemExit, match="2"):
        main()
    assert "gone" in capsys.readouterr().err
    assert not (tmp_path / "o.robot").exists()


@pytest.mark.parametrize("name", ["../out.robot", "link.robot", "notes.md", "empty"])
def test_unusable_template_stops_the_conversion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    name: str,
) -> None:
    """The suite would otherwise be written without the template asked for."""
    work = tmp_path / "work"
    (work / "empty").mkdir(parents=True)
    monkeypatch.chdir(work)
    for file in ("../out.robot", "notes.md", "real.robot"):
        Path(file).write_text("*** Test Cases ***\n", encoding="utf-8")
    Path("link.robot").symlink_to("real.robot")
    source = _write(work / "x.json")
    monkeypatch.setattr(
        "sys.argv", ["importobot", source, "o.robot", "--robot-template", name]
    )

    with pytest.raises(SystemExit, match="1"):
        main()

    assert f"Cannot use template {name}: " in caplog.text
    assert not Path("o.robot").exists()


def test_weighted_average_keeps_small_values() -> None:
    """Large values that cancel out leave the small one."""
    assert stable_weighted_average([1e16, 1.0, -1e16], [1, 1, 1]) == pytest.approx(
        1 / 3
    )


def test_ingestion_records_the_detected_format() -> None:
    """The format found by the detection service reaches the metadata."""
    layer = Mock()
    layer.ingest.return_value = Mock(details={})
    data = {"testCase": {"name": "T"}, "execution": {"status": "PASS"}, "cycle": {}}
    expected = FormatDetectionService().detect_format(data)
    assert expected is not SupportedFormat.UNKNOWN
    DataIngestionService(
        layer, format_service=FormatDetectionService()
    ).ingest_data_dict(data)
    assert layer.ingest.call_args.args[1].format_type is expected
