"""Each algorithm of the optimization service searches in the right direction."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from importobot.services import optimization_service
from importobot.services.optimization_service import OptimizationService

START = {"x": 2.0}
BOUNDS = {"x": (0.0, 4.0)}


def square(parameters: dict[str, float]) -> float:
    """Return a score whose sign shows how it was passed on."""
    return parameters["x"] ** 2


def with_scenario(algorithm: str, **options: Any) -> OptimizationService:
    """Return a service that has one scenario for the algorithm."""
    service = OptimizationService()
    service.register_scenario(
        "case", square, dict(START), algorithm=algorithm, **options
    )
    return service


@pytest.mark.parametrize("maximize", [True, False])
class TestDirection:
    """The optimizers have one direction; the service turns the score around."""

    def test_annealing(self, monkeypatch: pytest.MonkeyPatch, maximize: bool) -> None:
        """Simulated annealing always minimizes.

        GIVEN a scenario that maximizes or minimizes
        WHEN simulated annealing runs
        THEN it gets the cost, the start, the bounds and the options, and the
            score has the sign of the objective again
        """
        anneal = MagicMock(return_value=({"x": 3.0}, -9.0 if maximize else 9.0, {}))
        monkeypatch.setattr(optimization_service, "simulated_annealing", anneal)
        service = with_scenario(
            "simulated_annealing", maximize=maximize, parameter_bounds=BOUNDS
        )
        options = MagicMock()

        outcome = service.execute("case", annealing_config=options)

        cost, start, bounds = anneal.call_args.args
        assert cost({"x": 3.0}) == (-9.0 if maximize else 9.0)
        assert (start, bounds) == (START, BOUNDS)
        assert anneal.call_args.kwargs == {"config": options}
        assert (outcome.algorithm, outcome.parameters, outcome.score) == (
            "simulated_annealing",
            {"x": 3.0},
            9.0,
        )
        assert outcome.details == {"metadata": {}, "maximize": maximize}
        assert service.last_result("case") is outcome

    def test_gradient_descent(
        self, monkeypatch: pytest.MonkeyPatch, maximize: bool
    ) -> None:
        """Gradient descent always minimizes.

        GIVEN a scenario that maximizes or minimizes
        WHEN gradient descent runs
        THEN it gets the cost, the start and the bounds, and the score has the
            sign of the objective again
        """
        optimizer = MagicMock()
        found = ({"x": 3.0}, -9.0 if maximize else 9.0, {"steps": 1})
        optimizer.return_value.optimize.return_value = found
        monkeypatch.setattr(optimization_service, "GradientDescentOptimizer", optimizer)
        service = with_scenario(
            "gradient_descent", maximize=maximize, parameter_bounds=BOUNDS
        )
        options = MagicMock()

        outcome = service.execute("case", gradient_config=options)

        optimizer.assert_called_once_with(options)
        cost, start, bounds = optimizer.return_value.optimize.call_args.args
        assert cost({"x": 3.0}) == (-9.0 if maximize else 9.0)
        assert (start, bounds) == (START, BOUNDS)
        assert (outcome.algorithm, outcome.parameters, outcome.score) == (
            "gradient_descent",
            {"x": 3.0},
            9.0,
        )
        assert outcome.details == {"metadata": {"steps": 1}, "maximize": maximize}
        assert service.last_result("case") is outcome

    def test_genetic_algorithm(self, maximize: bool) -> None:
        """The genetic algorithm always maximizes its fitness.

        GIVEN a scenario that maximizes or minimizes
        WHEN the genetic algorithm runs
        THEN fitness grows with a better score, and the score has the sign of
            the objective again
        """
        optimizer = MagicMock()
        fitness_found = 9.0 if maximize else -9.0
        optimizer.optimize.return_value = ({"x": 3.0}, fitness_found, {"best": 1})
        service = with_scenario(
            "genetic_algorithm", maximize=maximize, parameter_bounds=BOUNDS
        )

        outcome = service.execute("case", genetic_optimizer=optimizer)

        given = optimizer.optimize.call_args.kwargs
        assert given.pop("fitness_function")({"x": 3.0}) == fitness_found
        assert given == {"parameter_ranges": BOUNDS, "initial_population": [START]}
        assert (outcome.algorithm, outcome.parameters, outcome.score) == (
            "genetic_algorithm",
            {"x": 3.0},
            9.0,
        )
        assert outcome.details == {"metadata": {"best": 1}, "maximize": maximize}
        assert service.last_result("case") is outcome


def test_ranges_are_derived_from_the_start() -> None:
    """The genetic algorithm needs ranges, so missing ones are made up.

    GIVEN a scenario without bounds
    WHEN the genetic algorithm runs
    THEN each range is half the value to both sides, or -1 to 1 around zero
    """
    optimizer = MagicMock()
    optimizer.optimize.return_value = ({}, 0.0, {})
    service = OptimizationService(default_algorithm="genetic_algorithm")
    service.register_scenario("case", square, {"x": 4.0, "y": -4.0, "z": 0.0})

    service.execute("case", genetic_optimizer=optimizer)

    assert optimizer.optimize.call_args.kwargs["parameter_ranges"] == {
        "x": (2.0, 6.0),
        "y": (-6.0, -2.0),
        "z": (-1.0, 1.0),
    }


def test_an_algorithm_can_be_chosen_for_one_run() -> None:
    """The choice for a run wins over the one of the scenario.

    GIVEN a scenario for gradient descent
    WHEN it runs with the genetic algorithm
    THEN that algorithm produced the outcome
    """
    optimizer = MagicMock()
    optimizer.optimize.return_value = ({}, 0.0, {})
    service = with_scenario("gradient_descent")

    outcome = service.execute(
        "case", algorithm="genetic_algorithm", genetic_optimizer=optimizer
    )

    assert outcome.algorithm == "genetic_algorithm"


def test_wrong_names_are_errors() -> None:
    """A wrong name of a scenario or an algorithm is reported with the choices.

    GIVEN a service with one scenario
    WHEN an unknown algorithm or scenario is named
    THEN the error repeats the name and lists the supported algorithms
    """
    service = with_scenario("gradient_descent")
    supported = r"\['genetic_algorithm', 'gradient_descent', 'simulated_annealing'\]"

    with pytest.raises(
        ValueError, match=f'^Unsupported algorithm "magic".*{supported}'
    ):
        service.execute("case", algorithm="magic")
    with pytest.raises(
        ValueError, match=f'^Unsupported algorithm "magic".*{supported}'
    ):
        service.register_scenario("other", square, START, algorithm="magic")
    with pytest.raises(KeyError, match='Unknown optimization scenario "other"'):
        service.execute("other")


def test_the_scenario_used_last_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    """Running or registering a scenario again protects it from eviction.

    GIVEN room for two scenarios, of which the older one just ran
    WHEN a third one is registered
    THEN the one that was not used is gone together with its result
    """
    monkeypatch.setattr(OptimizationService, "MAX_REGISTERED_SCENARIOS", 2)
    service = OptimizationService(cache_ttl_seconds=0)
    service.register_scenario("old", square, START)
    service.register_scenario("idle", square, START)
    service.execute("idle")
    service.execute("old")

    service.register_scenario("new", square, START)

    assert [service.has_scenario(name) for name in ("old", "idle", "new")] == [
        True,
        False,
        True,
    ]
    assert service.last_result("idle") is None
    assert service.last_result("old") is not None


def test_clear_forgets_everything() -> None:
    """A cleared service has neither scenarios nor results.

    GIVEN a service with a scenario that ran
    WHEN it is cleared
    THEN both are gone
    """
    service = with_scenario("gradient_descent")
    service.execute("case")

    service.clear()

    assert not service.has_scenario("case")
    assert service.last_result("case") is None
