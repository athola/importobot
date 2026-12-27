"""Evidence accumulation system for format detection confidence scoring.

Based on medallion architecture best practices and Bayesian evidence accumulation
research, this module provides a mathematically sound confidence scoring system
that avoids arbitrary scaling factors.

Key principles:
1. Evidence accumulation follows Bayesian principles
2. Confidence reflects quality of evidence, not just quantity
3. Handles edge cases, ties, and uncertainty quantification
4. Provides transparent reasoning for confidence scores
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from importobot.medallion.interfaces.enums import EvidenceSource, SupportedFormat
from importobot.utils.logging import get_logger

from .evidence_metrics import EvidenceMetrics
from .format_models import EvidenceWeight
from .independent_bayesian_scorer import IndependentBayesianScorer
from .shared_config import DEFAULT_FORMAT_PRIORS

logger = get_logger()

# Penalty constants are defined here so the ratios we enforce stay transparent.
# - PATTERN_MISMATCH_PENALTY pushes down confidence when regex checks fail.
# - SPARSE_EVIDENCE_PENALTY dampens formats that only hit generic indicators.
# - REQUIRED_FIELD_PENALTY handles cases where unique/strong keys are missing.
PATTERN_MISMATCH_PENALTY = 0.01
SPARSE_EVIDENCE_PENALTY = 0.1
REQUIRED_FIELD_PENALTY = 0.05
SPARSE_EVIDENCE_FORMATS = {
    SupportedFormat.TESTRAIL.name,
    SupportedFormat.TESTLINK.name,
}
REQUIRED_FIELD_FORMATS = {
    SupportedFormat.TESTRAIL.name,
    SupportedFormat.TESTLINK.name,
    SupportedFormat.ZEPHYR.name,
}


@dataclass
class EvidenceItem:
    """Single piece of evidence for format detection."""

    source: EvidenceSource  # Evidence source type (e.g., REQUIRED_KEY, FIELD_PATTERN)
    weight: EvidenceWeight  # Strength of this evidence
    confidence: float  # How certain we are about this evidence (0.0-1.0)
    details: str = ""  # Human-readable explanation

    @property
    def effective_weight(self) -> float:
        """Calculate effective weight considering confidence."""
        return self.weight.value * self.confidence


@dataclass
class FormatEvidenceProfile:
    """Complete evidence profile for a format detection attempt."""

    format_name: str
    evidence_items: list[EvidenceItem]
    total_possible_weight: float

    @property
    def total_evidence_weight(self) -> float:
        """Sum of all effective evidence weights."""
        return sum(item.effective_weight for item in self.evidence_items)

    @property
    def evidence_quality(self) -> float:
        """Average confidence across all evidence items."""
        if not self.evidence_items:
            return 0.0
        return sum(item.confidence for item in self.evidence_items) / len(
            self.evidence_items
        )

    @property
    def unique_evidence_count(self) -> int:
        """Count of unique-level evidence items."""
        return sum(
            1
            for item in self.evidence_items
            if item.weight == EvidenceWeight.UNIQUE and item.confidence > 0.0
        )


class EvidenceAccumulator:
    """Bayesian evidence accumulator for format detection confidence scoring.

    This class implements a principled approach to confidence scoring that:
    1. Accumulates evidence using Bayesian principles
    2. Handles uncertainty and evidence quality
    3. Provides tie-breaking mechanisms
    4. Handles edge cases and data skew
    """

    # Use shared format priors configuration
    FORMAT_PRIORS = DEFAULT_FORMAT_PRIORS

    # Confidence thresholds based on evidence accumulation research
    HIGH_CONFIDENCE_THRESHOLD = 0.8

    def __init__(self) -> None:
        """Initialize the evidence accumulator with empty evidence profiles."""
        self.evidence_profiles: dict[str, FormatEvidenceProfile] = {}
        # Initialize Independent Bayesian scorer (mathematically rigorous approach)
        self.bayesian_scorer = IndependentBayesianScorer(
            format_priors=self.FORMAT_PRIORS
        )

    def add_evidence(self, format_name: str, evidence: EvidenceItem) -> None:
        """Add a piece of evidence for a format."""
        if format_name not in self.evidence_profiles:
            self.evidence_profiles[format_name] = FormatEvidenceProfile(
                format_name=format_name, evidence_items=[], total_possible_weight=0.0
            )

        self.evidence_profiles[format_name].evidence_items.append(evidence)

    def set_total_possible_weight(self, format_name: str, weight: float) -> None:
        """Set the total possible weight for a format."""
        if format_name not in self.evidence_profiles:
            self.evidence_profiles[format_name] = FormatEvidenceProfile(
                format_name=format_name,
                evidence_items=[],
                total_possible_weight=weight,
            )
        else:
            self.evidence_profiles[format_name].total_possible_weight = weight

    def calculate_all_format_likelihoods(self) -> dict[str, float]:
        """Calculate likelihoods for all formats with research-backed ratio capping.

        This method implements the hybrid approach from research:
        1. Calculate raw likelihoods for all formats using evidence metrics
        2. Apply likelihood ratio capping (max 3:1) to prevent extreme discrimination
        3. Maintain discriminative power while ensuring numerical stability

        Returns:
            Dictionary mapping format names to calibrated likelihoods
        """
        if not self.evidence_profiles:
            return {}

        # Collect metrics for all formats
        all_metrics = {}
        for format_name, profile in self.evidence_profiles.items():
            all_metrics[format_name] = self._profile_to_metrics(profile)

        # Use the Bayesian scorer's research-backed approach
        calibrated_likelihoods = self.bayesian_scorer.calculate_all_format_likelihoods(
            all_metrics
        )

        return calibrated_likelihoods

    def calculate_multi_class_confidence(
        self, format_likelihoods: dict[str, float]
    ) -> dict[str, int | float]:
        """Calculate properly normalized multi-class Bayesian confidence scores.

        This implements the mathematically correct multi-class Bayesian formula:
            P(H_i|E) = P(E|H_i) * P(H_i) / Σ_j[P(E|H_j) * P(H_j)]

        where the denominator sums over ALL format hypotheses, not just
        the binary "format vs not-format" case.

        Args:
            format_likelihoods: Dictionary mapping format names to their
                evidence-derived likelihoods P(E|H_i)

        Returns:
            Dictionary mapping format names to normalized posterior probabilities
        """
        posteriors = {}

        # Calculate denominator: sum of P(E|H_j) * P(H_j) for all formats
        denominator = 0.0
        for fmt, likelihood in format_likelihoods.items():
            prior = self.FORMAT_PRIORS.get(fmt, 0.1)
            denominator += likelihood * prior

        # Avoid division by zero
        if denominator < 1e-15:
            # No format can explain the evidence - return uniform low confidence
            # Note: dict comprehension for type checker compatibility
            return {fmt: 0.0 for fmt in format_likelihoods}  # noqa: C420

        # Calculate normalized posteriors
        for fmt, likelihood in format_likelihoods.items():
            prior = self.FORMAT_PRIORS.get(fmt, 0.1)
            posteriors[fmt] = (likelihood * prior) / denominator

        return posteriors

    def _profile_to_metrics(self, profile: FormatEvidenceProfile) -> EvidenceMetrics:
        """Convert FormatEvidenceProfile to standardized EvidenceMetrics.

        Applies complexity enhancement to improve format detection accuracy.

        Returns standardized evidence metrics for format detection.
        """
        # Calculate completeness ratio
        if profile.total_possible_weight > 0:
            completeness = min(
                1.0, profile.total_evidence_weight / profile.total_possible_weight
            )
        else:
            completeness = 0.0

        # Calculate evidence quality (average confidence)
        quality = profile.evidence_quality

        # Calculate normalized uniqueness strength
        unique_count = profile.unique_evidence_count
        total_count = len(profile.evidence_items)

        # Base uniqueness calculation
        base_uniqueness = 0.0
        if total_count > 0:
            unique_weight_sum = sum(
                item.weight.value * item.confidence
                for item in profile.evidence_items
                if item.weight == EvidenceWeight.UNIQUE
            )
            total_weight_sum = sum(
                item.weight.value * item.confidence for item in profile.evidence_items
            )

            if total_weight_sum > 0:
                base_uniqueness = unique_weight_sum / total_weight_sum

        penalty_factor = 1.0
        if any(
            item.source == EvidenceSource.FIELD_PATTERN_MISMATCH
            for item in profile.evidence_items
        ):
            penalty_factor = min(penalty_factor, PATTERN_MISMATCH_PENALTY)
        elif (
            profile.format_name in SPARSE_EVIDENCE_FORMATS
            and unique_count == 0
            and total_count <= 3
        ):
            # Penalize formats that only produced generic indicators. This keeps simple
            # "tests" payloads from being misclassified as TestRail or TestLink.
            penalty_factor = min(penalty_factor, SPARSE_EVIDENCE_PENALTY)
        elif profile.format_name in REQUIRED_FIELD_FORMATS and any(
            item.source.is_missing() for item in profile.evidence_items
        ):
            # Missing required indicators should dramatically reduce confidence for the
            # structured formats that rely on them.
            penalty_factor = min(penalty_factor, REQUIRED_FIELD_PENALTY)

        return EvidenceMetrics(
            completeness=completeness,
            quality=quality,
            uniqueness=base_uniqueness,
            evidence_count=total_count,
            unique_count=unique_count,
            penalty_factor=penalty_factor,
        )

    def get_parameter_summary(self) -> dict[str, Any]:
        """Get summary of optimized weighted evidence parameters."""
        return self.bayesian_scorer.get_parameter_summary()
