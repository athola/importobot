"""The same structure is detected the same way, whatever happened before."""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from importobot.medallion.bronze.detection_cache import DetectionCache
from importobot.medallion.bronze.format_detector import FormatDetector
from importobot.medallion.interfaces.enums import SupportedFormat


def _xray(count: int) -> dict[str, Any]:
    return {
        "issues": [
            {"key": f"P-{i}", "testInfo": {"steps": []}, "summary": "s" * 40}
            for i in range(count)
        ]
    }


def _zephyr(count: int) -> dict[str, Any]:
    return {
        "testCase": {"name": "a"},
        "execution": {"status": "PASS"},
        "steps": [{"step": f"do {i}", "note": "n" * 40} for i in range(count)],
    }


def _testlink(count: int) -> dict[str, Any]:
    return {
        "testsuite": {
            "testcase": [
                {"internalid": i, "externalid": i, "node_order": i, "summary": "s" * 40}
                for i in range(count)
            ]
        }
    }


def _testrail(count: int) -> dict[str, Any]:
    return {
        "suite_id": 1,
        "cases": [
            {"id": i, "title": "t" * 40, "suite_id": 1, "milestone_id": 2}
            for i in range(count)
        ],
    }


@pytest.mark.parametrize("build", [_xray, _zephyr, _testlink, _testrail])
def test_size_does_not_change_the_format(
    build: Callable[[int], dict[str, Any]],
) -> None:
    """A long export has the same format as a short one."""
    small = FormatDetector().detect_format(build(2))

    assert small not in (SupportedFormat.UNKNOWN, SupportedFormat.GENERIC)
    assert FormatDetector().detect_format(build(1500)) == small


def test_unrelated_data_stays_unknown_at_any_size() -> None:
    """More records do not turn other data into tests."""
    data = {"inventory": [{"sku": i, "label": f"widget {i}"} for i in range(3000)]}

    assert FormatDetector().detect_format(data) == SupportedFormat.UNKNOWN


@pytest.mark.parametrize("name", ["testCase", "node_order"])
def test_cached_results_respect_letter_case(name: str) -> None:
    """Keys that differ only in case can belong to different formats."""
    expected = FormatDetector().detect_format({name: "v"})
    detector = FormatDetector()
    detector.detect_format({name.upper(): "v"})

    assert detector.detect_format({name: "v"}) == expected


@pytest.fixture
def frequent_thread_switches() -> Iterator[None]:
    """Make races between threads likely."""
    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(previous)


@pytest.mark.usefixtures("frequent_thread_switches")
def test_threads_can_share_a_detector() -> None:
    """Evidence for one document never counts for another."""
    documents: list[dict[str, Any]] = [
        {"testCase": {}, "execution": {}, "cycle": {}},
        {"testsuites": {"testsuite": [{"testcase": 1}]}},
        {"testInfo": {}, "testExecutions": []},
        {"suite_id": 1, "project_id": 2, "cases": []},
    ]
    expected = [FormatDetector().get_all_format_confidences(d) for d in documents]
    detector = FormatDetector()
    wrong: list[int] = []

    def detect(index: int) -> None:
        for _ in range(200):
            result = detector.get_all_format_confidences(documents[index])
            if result != expected[index]:
                wrong.append(index)

    threads = [threading.Thread(target=detect, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert wrong == []


def test_repeated_content_is_no_attack(caplog: pytest.LogCaptureFixture) -> None:
    """Content that comes back after it was dropped is stored again."""
    cache = DetectionCache(max_cache_size=1)
    for _ in range(6):
        for data in ({"a": 1}, {"b": 1}):
            cache.cache_detection_result(data, SupportedFormat.GENERIC)
            assert cache.get_cached_detection_result(data) == SupportedFormat.GENERIC

    assert "attack" not in caplog.text
