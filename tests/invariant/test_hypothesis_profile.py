"""The profile named in HYPOTHESIS_PROFILE decides how many examples run."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

TARGET = (
    "test_configuration_invariants.py::TestConfigurationInvariants::"
    "test_encryption_config_consistency_invariant"
)


@pytest.mark.parametrize(("profile", "examples"), [(None, 30), ("dev", 100)])
def test_profile_sets_the_number_of_examples(
    profile: str | None, examples: int
) -> None:
    """A test that names its own number runs at least as many as the profile."""
    environment = {k: v for k, v in os.environ.items() if k != "HYPOTHESIS_PROFILE"}
    if profile:
        environment["HYPOTHESIS_PROFILE"] = profile
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    command += ["-p", "no:xdist", "-o", "addopts=", "--hypothesis-show-statistics"]
    result = subprocess.run(
        [*command, str(Path(__file__).with_name(TARGET))],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    ran = re.search(
        r"generate phase.*?(\d+) passing(?: examples|,)", result.stdout, re.S
    )
    assert ran is not None, result.stdout
    assert int(ran[1]) == examples
