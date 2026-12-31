"""Configuration for invariant tests using Hypothesis.

This module provides shared configuration and fixtures for property-based
invariant testing across the entire codebase.
"""

import os
from pathlib import Path
from typing import Any

import pytest
from hypothesis import Verbosity, settings

pytestmark = pytest.mark.slow


def pytest_collection_modifyitems(session: Any, config: Any, items: Any) -> None:
    """Mark invariant tests as slow to keep Hypothesis runs consistent."""
    base_dir = Path(__file__).parent.resolve()
    for item in items:
        try:
            path = Path(item.fspath).resolve()
        except TypeError:  # pragma: no cover
            continue
        if base_dir in path.parents or path.parent == base_dir:
            item.add_marker(pytest.mark.slow)
            if "HYPOTHESIS_PROFILE" in os.environ:
                _run_all_examples_of_profile(item)


def _run_all_examples_of_profile(item: Any) -> None:
    """Raise the number of examples and the time limit to those of the profile.

    Most tests name both for the quick default run, and Hypothesis lets those win
    over the profile. It has no public way to change them afterwards.
    """
    function = getattr(item.obj, "__func__", item.obj)
    own = getattr(function, "_hypothesis_internal_use_settings", None)
    if own is None:
        return
    profile = settings()
    deadline = own.deadline
    if deadline is not None and profile.deadline is not None:
        deadline = max(deadline, profile.deadline)
    function._hypothesis_internal_use_settings = settings(
        own,
        max_examples=max(own.max_examples, profile.max_examples),
        deadline=deadline,
    )


# Configure Hypothesis settings for invariant tests
settings.register_profile(
    "ci",
    max_examples=20,
    verbosity=Verbosity.normal,
    deadline=5000,  # 5 seconds per test
    suppress_health_check=[],
)

settings.register_profile(
    "dev",
    max_examples=100,
    verbosity=Verbosity.verbose,
    deadline=10000,  # 10 seconds per test
    suppress_health_check=[],
)

settings.register_profile(
    "thorough",
    max_examples=500,
    verbosity=Verbosity.verbose,
    deadline=30000,  # 30 seconds per test
    suppress_health_check=[],
)

settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))
