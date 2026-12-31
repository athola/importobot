# Invariant Tests

Property-based tests using [Hypothesis](https://hypothesis.readthedocs.io/) to validate system-wide invariants.

## Purpose

Tests fundamental properties that must always hold true, regardless of input:
- Confidence scores remain within valid bounds (0.0-1.0)
- JSON that is parsed and written again stays the same
- Conversion pipeline preserves essential test data
- Security sanitization handles all inputs safely
- Configuration validation catches all invalid states

## Quick Start

```bash
# Run all invariant tests (CI profile: 20 examples)
make test

# Development profile (100 examples)
HYPOTHESIS_PROFILE=dev pytest tests/invariant/ -v

# Thorough validation (500 examples)
HYPOTHESIS_PROFILE=thorough pytest tests/invariant/ -v
```

## Test Coverage

- `test_core_invariants.py` - JSON safety, file operations, path validation
- `test_format_detection_invariants.py` - Detection confidence and determinism
- `test_conversion_pipeline_invariants.py` - Data preservation and output validity
- `test_configuration_invariants.py` - Config validation and consistency
- `test_medallion_invariants.py` - Data lineage and quality metrics
- `test_security_invariants.py` - Sanitization and dangerous pattern detection
- `test_bronze_storage_invariants.py` - Stored records and their retrieval
- `test_api_retrieval_invariants.py` - Command-line tokens win over the environment
- `test_telemetry_invariants.py` - Reading environment settings, and cache statistics
- `test_hypothesis_profile.py` - The profile decides how many examples run

## Documentation

The [testing guide](../../wiki/Testing.md#invariant-tests) explains when to write an invariant test and how to choose a profile.
