# Testing Guide

This guide details how tests are organized, executed, and written within the Importobot project.

## Table of Contents

- [Overview](#overview)
- [Unit Tests](#unit-tests)
- [Invariant Tests](#invariant-tests)
- [Integration Tests](#integration-tests)
- [Running Tests](#running-tests)
- [Mutation Tests](#mutation-tests)

## Overview

The suite has about 5,000 tests of three main types:

- **Unit tests**: Verify individual components in isolation.
- **Integration tests**: Validate end-to-end workflows and interactions between components.
- **Invariant tests**: Use property-based testing to ensure core rules hold true across a wide range of inputs.

For a detailed breakdown of test types and their locations, see the [Test Structure](How-to-Navigate-this-Codebase.md#test-structure) section in the codebase navigation guide.

## Unit Tests

`tests/unit/` holds most of the suite. The folders follow `src/importobot/`, for example `tests/unit/medallion/` and `tests/unit/services/`. A unit test does not use the network and does not start other programs. Write files only below pytest's `tmp_path`.

Shared data and helpers are in `tests/fixtures/` and `tests/utils/`. Use them before you write your own.

## Invariant Tests

Invariant tests, also known as property-based tests, are used to validate rules that must always hold true, regardless of the input. We use the [Hypothesis](https://hypothesis.readthedocs.io/) library to automatically generate a wide range of inputs and search for counterexamples that break our invariants.

This is particularly useful for testing things like:

- **Data serialization:** Ensuring that data is not lost or corrupted when it is serialized and deserialized.
- **Format detection:** Verifying that the confidence scores for format detection are always within a valid range.
- **Security:** Checking that sanitization functions correctly remove malicious input.

By using invariant tests, we can catch a wide range of bugs that would be difficult to find with traditional example-based testing.

## Integration Tests

### Purpose

Validate end-to-end workflows and component interactions:
- JSON → Robot Framework conversion pipeline
- Selenium test execution
- API integration workflows
- Security validation in CI/CD
- Bulk conversion operations

### Key Integration Tests

**Full pipeline** (`test_conversion_process.py`): writes a JSON file, converts it and checks the suite.

**Selenium** (`test_selenium_execution.py`): converts a test case and runs the suite against a local mock server.

**Security** (`test_security_validation_cicd.py`): checks that dangerous operations are blocked and safe ones pass.

## Running Tests

### Basic Commands

```bash
# Run all tests except those marked "slow"
make test

# Run every test
make test-all

# Run every test and print the coverage
make coverage

# Run linting, type checks, tests and security checks before a pull request
make validate
```

### Running Specific Tests

```bash
# Run all unit tests
pytest tests/unit/ -v

# Run all integration tests
pytest tests/integration/ -v

# Run all invariant tests
pytest tests/invariant/ -v

# Run a specific test file
pytest tests/unit/test_json_converter.py -v

# Run a single test class
pytest tests/unit/test_json_converter.py::TestJsonToRobotConverterPublicAPI -v

# Run a single test method
pytest tests/unit/test_json_converter.py::TestJsonToRobotConverterPublicAPI::test_convert_json_string_invalid_json -v

# Run tests with a name matching a keyword
pytest -k "security" -v
```

### Advanced Options

```bash
# Stop on the first failure
pytest -x

# Show print statements in the output
pytest -s

# Run tests in parallel (requires pytest-xdist)
pytest -n auto

# Generate an HTML coverage report
pytest --cov=importobot --cov-report=html
open htmlcov/index.html
```

### Hypothesis Test Profiles

For the invariant tests, you can control the thoroughness of the search with Hypothesis profiles:

```bash
# 20 examples for each test (default)
pytest tests/invariant/

# 100 examples
HYPOTHESIS_PROFILE=dev pytest tests/invariant/

# 500 examples
HYPOTHESIS_PROFILE=thorough pytest tests/invariant/
```

## Mutation Tests

Coverage shows that a line ran, not that a test checks it. `make mutation` changes the code in small ways and reports the changes that no test notices. The modules and tests are listed under `[tool.mutmut]` in `pyproject.toml`.

```bash
make mutation
```

## Further Reading

- [Hypothesis Documentation](https://hypothesis.readthedocs.io/)
- [pytest Documentation](https://docs.pytest.org/)
- [Property-Based Testing](https://increment.com/testing/in-praise-of-property-based-testing/)
- [Test-Driven Development](https://martinfowler.com/bliki/TestDrivenDevelopment.html)
- [Importobot Contributing Guide](Contributing.md)
