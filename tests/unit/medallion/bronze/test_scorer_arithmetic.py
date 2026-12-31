"""The documented formulas of the Bayesian scorer, with values worked out by hand."""

from __future__ import annotations

from typing import Any

import pytest

from importobot.medallion.bronze.evidence_metrics import EvidenceMetrics
from importobot.medallion.bronze.independent_bayesian_scorer import (
    BayesianConfiguration,
    EvidenceType,
    IndependentBayesianScorer,
)


def metrics(
    completeness: float = 0.5,
    quality: float = 0.5,
    uniqueness: float = 0.0,
    count: int = 5,
    **options: float,
) -> EvidenceMetrics:
    """Return metrics that leave every bonus out unless it is asked for."""
    return EvidenceMetrics(completeness, quality, uniqueness, count, 0, **options)


@pytest.fixture(name="scorer")
def scorer_fixture() -> IndependentBayesianScorer:
    """Return a scorer with two equally likely formats and a third one."""
    return IndependentBayesianScorer({"TESTRAIL": 0.4, "ZEPHYR": 0.4, "GENERIC": 0.2})


class TestLikelihood:
    """Each metric becomes 0.05 + 0.85 * value, raised when it is high."""

    @pytest.mark.parametrize(
        ("kind", "value", "expected"),
        [
            ("quality", 0.0, 0.05),
            ("quality", 0.5, 0.475),
            ("quality", 0.9, 0.815),
            ("quality", 1.0, 0.85),
            ("completeness", 1.0, 0.85),
            ("uniqueness", 0.8, 0.73),
            ("uniqueness", 0.82, 0.8964),
            ("uniqueness", 0.9, 0.9),
            ("uniqueness", 1.0, 0.95),
        ],
    )
    def test_one_metric(
        self,
        scorer: IndependentBayesianScorer,
        kind: str,
        value: float,
        expected: float,
    ) -> None:
        """A high value counts more, up to the limit of its kind.

        GIVEN one metric at or around a threshold
        WHEN its likelihood is computed
        THEN it is the documented value
        """
        changes: dict[str, Any] = {kind: value}
        given = metrics(**changes)

        likelihoods = scorer.get_evidence_likelihoods(given)

        assert likelihoods[kind] == pytest.approx(expected)
        assert set(likelihoods) == {*(e.value for e in EvidenceType), "overall"}

    def test_the_metrics_are_multiplied(
        self, scorer: IndependentBayesianScorer
    ) -> None:
        """The overall likelihood is the product, reduced by the penalty.

        GIVEN three metrics and a penalty of one half
        WHEN the likelihood is computed
        THEN it is half the product of the three likelihoods
        """
        given = metrics(0.2, 0.4, 0.6, penalty_factor=0.5)

        assert scorer.calculate_likelihood(given) == pytest.approx(
            0.22 * 0.39 * 0.56 * 0.5
        )

    @pytest.mark.parametrize(("uniqueness", "boost"), [(0.0, 1.0), (0.5, 1.35)])
    def test_unique_evidence_discriminates(
        self, scorer: IndependentBayesianScorer, uniqueness: float, boost: float
    ) -> None:
        """Uniqueness raises the discriminative score by up to 70 percent.

        GIVEN evidence with or without unique parts
        WHEN the discriminative score is computed
        THEN it is the likelihood times 1 + 0.7 * uniqueness
        """
        given = metrics(uniqueness=uniqueness)

        assert scorer.calculate_discriminative_score(given) == pytest.approx(
            scorer.calculate_likelihood(given) * boost
        )


class TestAllFormats:
    """Likelihoods of several formats stay within a bounded ratio."""

    @pytest.mark.parametrize(
        ("best", "worst", "ratio"),
        [
            (metrics(1, 1, 1), metrics(0, 0, 0), 3.0),
            (metrics(0.5, 0.5, 0.5), metrics(0, 0, 0), 1.5),
        ],
    )
    def test_the_ratio_is_capped(
        self,
        scorer: IndependentBayesianScorer,
        best: EvidenceMetrics,
        worst: EvidenceMetrics,
        ratio: float,
    ) -> None:
        """Weak evidence may separate formats less than strong evidence.

        GIVEN a format with evidence and one without
        WHEN the likelihoods are computed together
        THEN the better one is unchanged and the other is a fixed part of it
        """
        result = scorer.calculate_all_format_likelihoods({"A": best, "B": worst})

        assert result["A"] == pytest.approx(scorer.calculate_likelihood(best))
        assert result["B"] == pytest.approx(result["A"] / ratio)

    def test_close_likelihoods_are_unchanged(
        self, scorer: IndependentBayesianScorer
    ) -> None:
        """The cap only touches what is out of the band.

        GIVEN two formats with similar evidence
        WHEN the likelihoods are computed together
        THEN both keep their own
        """
        both = {"A": metrics(0.5), "B": metrics(0.45)}

        assert scorer.calculate_all_format_likelihoods(both) == pytest.approx(
            {name: scorer.calculate_likelihood(m) for name, m in both.items()}
        )

    @pytest.mark.parametrize(
        ("complexity", "factor"), [(0.0, 1.0), (0.5, 1.15), (1.0, 1.3)]
    )
    def test_complex_evidence_counts_more(
        self, scorer: IndependentBayesianScorer, complexity: float, factor: float
    ) -> None:
        """Complexity raises a likelihood by up to 30 percent.

        GIVEN evidence of a certain complexity
        WHEN the likelihood is computed among all formats
        THEN it is raised by 0.3 * complexity
        """
        given = metrics(complexity_score=complexity)

        result = scorer.calculate_all_format_likelihoods({"A": given})

        assert result["A"] == pytest.approx(scorer.calculate_likelihood(given) * factor)

    def test_no_formats_give_no_likelihoods(
        self, scorer: IndependentBayesianScorer
    ) -> None:
        """Nothing to compare is not an error.

        GIVEN no formats
        WHEN likelihoods or the distribution are computed
        THEN the result is empty
        """
        assert scorer.calculate_all_format_likelihoods({}) == {}
        assert scorer.calculate_posterior_distribution({}) == {}


class TestPosterior:
    """Bayes' theorem over all formats."""

    @pytest.mark.parametrize(
        ("given", "strength"),
        [
            (None, 1.0),
            (metrics(0.8, 0.8), 0.8),
            (metrics(0.8, 0.8, 0.5), 0.95),
            (metrics(0.8, 0.8, count=4), 0.8),
            (metrics(0.8, 0.8, count=3), 0.72),
            (metrics(0.8, 0.8, count=2), 0.64),
            (metrics(0.8, 0.8, count=1), 0.56),
            (metrics(0.8, 0.8, complexity_score=0.5), 0.95),
            (metrics(0.1, 0.6), 0.5),
        ],
    )
    def test_other_formats_share_the_evidence(
        self,
        scorer: IndependentBayesianScorer,
        given: EvidenceMetrics | None,
        strength: float,
    ) -> None:
        """The strength of the evidence scales the likelihood of the others.

        GIVEN evidence with a likelihood of one half for TestRail
        WHEN the posterior is computed
        THEN the others get 0.01 + 0.49 * 0.25, times their own factor
        """
        base = (0.01 + 0.49 * 0.25) * strength
        others = base * 1.0 * 0.4 + base * 1.2 * 0.2

        posterior = scorer.calculate_posterior(0.5, "TESTRAIL", given)

        assert posterior == pytest.approx(0.2 / (0.2 + others))

    @pytest.mark.parametrize(
        ("other", "factor"),
        [
            ("testlink", 1.1),
            ("TESTRAIL", 0.9),
            ("JIRA_XRAY", 1.0),
            ("ZEPHYR", 1.0),
            ("GENERIC", 1.2),
            ("UNKNOWN", 1.5),
            ("SOMETHING", 1.0),
        ],
    )
    @pytest.mark.parametrize(("quality", "doubt"), [(0.5, 1.0), (0.3, 1.2)])
    def test_an_ambiguous_format_takes_a_larger_share(
        self, other: str, factor: float, quality: float, doubt: float
    ) -> None:
        """Each format has its own factor, and poor evidence raises all of them.

        GIVEN one other format and evidence of good or poor quality
        WHEN the posterior is computed
        THEN the share of the other format is scaled by both factors
        """
        scorer = IndependentBayesianScorer({"MINE": 0.5, other: 0.5})
        given = metrics(1.2 - quality, quality)
        share = (0.01 + 0.49 * 0.25) * factor * doubt * 0.6

        assert scorer.calculate_posterior(0.5, "MINE", given) == pytest.approx(
            0.5 / (0.5 + share)
        )

    def test_the_distribution_adds_up(self, scorer: IndependentBayesianScorer) -> None:
        """Every format gets its weighted share of the whole.

        GIVEN evidence for a known format and for one without a prior
        WHEN the distribution is computed
        THEN the unknown one has the prior 0.1 and the sum is one
        """
        good, poor = metrics(1, 1), metrics(0, 0)
        weights = {
            "TESTRAIL": 0.85 * 0.85 * 0.05 * 0.4,
            "NEW": 0.05 * 0.05 * 0.05 * 0.1,
        }

        result = scorer.calculate_posterior_distribution(
            {"TESTRAIL": good, "NEW": poor}
        )

        total = sum(weights.values())
        assert result == pytest.approx({k: v / total for k, v in weights.items()})

    def test_confidence_reports_its_parts(
        self, scorer: IndependentBayesianScorer
    ) -> None:
        """The confidence comes with the numbers it was made from.

        GIVEN evidence for one format
        WHEN its confidence is computed
        THEN posterior, likelihood and prior are returned
        """
        given = metrics(0.8, 0.8)
        likelihood = scorer.calculate_likelihood(given)

        assert scorer.calculate_confidence(given, "GENERIC") == {
            "confidence": scorer.calculate_posterior(likelihood, "GENERIC", given),
            "likelihood": likelihood,
            "prior": 0.2,
        }
        assert scorer.calculate_confidence(given, "NEW")["prior"] == 0.1


class TestConfiguration:
    """Values outside the documented bounds are refused."""

    @pytest.mark.parametrize(
        ("changes", "valid"),
        [
            ({}, True),
            ({"min_evidence_not_format": 0.0}, False),
            ({"min_evidence_not_format": 0.05}, False),
            ({"evidence_not_format_scale": 0.0}, False),
            ({"evidence_not_format_scale": 1.0}, False),
            ({"evidence_not_format_exponent": 1.0}, True),
            ({"evidence_not_format_exponent": 0.9}, False),
            ({"evidence_not_format_exponent": 5.0}, True),
            ({"evidence_not_format_exponent": 5.1}, False),
            ({"numerical_epsilon": 1e-20}, False),
            ({"numerical_epsilon": 1e-10}, False),
        ],
    )
    def test_bounds(self, changes: dict[str, Any], valid: bool) -> None:
        """Each parameter has its own bounds.

        GIVEN a configuration with one value on or past a bound
        WHEN it is validated
        THEN only the documented range is accepted
        """
        assert BayesianConfiguration(**changes).validate() is valid

    def test_the_summary_is_complete(self, scorer: IndependentBayesianScorer) -> None:
        """The summary shows what the scorer works with.

        GIVEN a scorer with its own priors
        WHEN the summary is read
        THEN it holds the priors, the constants and the parameters in use
        """
        summary = scorer.get_parameter_summary()

        assert summary["format_priors"] == scorer.format_priors
        assert summary["bayesian_config"]["evidence_not_format_scale"] == 0.49
        assert summary["bayesian_config_valid"] is True
        assert summary["p_e_not_h_mode"] == "hardcoded"
        assert summary["p_e_not_h_params"] == {"a": 0.01, "b": 0.49, "c": 2.0}
