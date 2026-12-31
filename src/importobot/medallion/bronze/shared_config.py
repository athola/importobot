"""Constants that format detection and confidence scoring share."""

# How likely each format is before looking at the evidence. The priors sum to 1.0,
# because the formula takes the formats as exclusive and complete: a file has
# exactly one of them. A hybrid export needs a multi-label classifier instead.
#
# The values are estimates of how common each format is.
DEFAULT_FORMAT_PRIORS = {
    "JIRA_XRAY": 0.30,
    "TESTRAIL": 0.25,
    "TESTLINK": 0.20,
    "ZEPHYR": 0.20,
    "GENERIC": 0.04,
    "UNKNOWN": 0.01,
}

# Common field sets for format detection
TESTRAIL_COMMON_FIELDS = {
    "runs",
    "cases",
    "results",
    "suite_id",
    "project_id",
}

# How P(E|¬H), the probability of the evidence in another format, is estimated:
# "hardcoded" uses P_E_NOT_H_HARDCODED and "learned" uses P_E_NOT_H_LEARNED.
# Both are parameters of a + b * (1 - L) ** c.
P_E_NOT_H_MODE = "hardcoded"

# Hardcoded P(E|¬H) parameters (quadratic decay)
# With these values:
# - Strong evidence (L>0.9) → confidence >0.8
# - Zero evidence (L=0) → very low confidence
# - Perfect evidence (L=1.0) with prior=0.1 → posterior ≈0.92
P_E_NOT_H_HARDCODED = {
    "a": 0.01,  # Minimum P(E|¬H) for perfect evidence
    "b": 0.49,  # Scale factor
    "c": 2.0,  # Quadratic decay exponent
}

# Copy the values that scripts/src/importobot_scripts/train_bayesian_parameters.py
# prints. The defaults are the hardcoded ones.
P_E_NOT_H_LEARNED = {
    "a": 0.01,
    "b": 0.49,
    "c": 2.0,
    "training_mse": None,  # Mean squared error on training data
    "improvement_over_hardcoded": None,  # Percentage improvement
}
