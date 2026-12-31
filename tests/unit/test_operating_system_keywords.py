"""Keywords for file, directory and environment steps."""

from __future__ import annotations

from pathlib import Path

import pytest

from importobot.core.keywords.generators import OperatingSystemKeywordGenerator

DEFAULTS = Path.home() / "importobot"


@pytest.mark.parametrize(
    ("description", "test_data", "keyword"),
    [
        (
            "Create a file",
            "path: /srv/a.txt, content: some text",
            "Create File    /srv/a.txt    some text",
        ),
        ("Read the file", "path: /srv/a.txt", "Get File    /srv/a.txt"),
        ("View the log file", "look at /srv/app.log", "Get File    /srv/app.log"),
        (
            "Copy the file",
            "source: /srv/a.txt, destination: /srv/b.txt",
            "Copy File    /srv/a.txt    /srv/b.txt",
        ),
        ("Delete the file", "path: /srv/a.txt", "Remove File    /srv/a.txt"),
        ("Remove the file", "drop /srv/old.json", "Remove File    /srv/old.json"),
        ("Create a directory", "path: /srv/new", "Create Directory    /srv/new"),
        ("List the directory", "directory: /srv", "List Directory    /srv"),
        ("Remove the directory", "dir: /srv/old", "Remove Directory    /srv/old"),
        (
            "Set an environment variable",
            "name: MODE, value: fast",
            "Set Environment Variable    MODE    fast",
        ),
        (
            "Get an environment variable",
            "name: MODE",
            "Get Environment Variable    MODE",
        ),
        ("Show the date", "command: date", "Run    date"),
    ],
)
def test_step_becomes_the_matching_keyword(
    description: str, test_data: str, keyword: str
) -> None:
    """The keyword uses the values that the step gives."""
    step = {"step": description, "test_data": test_data}

    lines = OperatingSystemKeywordGenerator().generate_step_keywords(step)

    assert lines[-1] == keyword


@pytest.mark.parametrize(
    ("description", "keyword"),
    [
        (
            "Create a file",
            f"Create File    {DEFAULTS}/test_file.txt    Default content",
        ),
        ("Read the file", f"Get File    {DEFAULTS}/test_file.txt"),
        (
            "Copy the file",
            f"Copy File    {DEFAULTS}/source.txt    {DEFAULTS}/destination.txt",
        ),
        ("Delete the file", f"Remove File    {DEFAULTS}/test_file.txt"),
        ("Create a directory", f"Create Directory    {DEFAULTS}/test_dir"),
        ("List the directory", f"List Directory    {DEFAULTS}"),
        ("Remove the directory", f"Remove Directory    {DEFAULTS}/test_dir"),
    ],
)
def test_a_missing_path_stays_in_the_importobot_folder(
    description: str, keyword: str
) -> None:
    """A step without a path never touches a shared or system directory."""
    lines = OperatingSystemKeywordGenerator().generate_step_keywords(
        {"step": description, "test_data": ""}
    )

    assert lines[-1] == keyword
