# Importobot Scripts

This subproject contains demo and utility scripts for the Importobot test migration tool.

## Contents

- **interactive_demo.py** - Interactive business benefits demonstration
- **demo_config.py** - Configuration management for demos
- **demo_logging.py** - Enhanced logging for demo scripts
- **demo_scenarios.py** - Business scenario modeling
- **demo_validation.py** - Input validation and security
- **generate_enterprise_tests.py** - Enterprise test case generator
- **generate_zephyr_tests.py** - Zephyr test case generator
- **example_*.py** - Examples of the Python API and the command line
- **benchmarks/** - Benchmark script, dashboard and ASV charts
- **train_bayesian_parameters.py** - Fits the parameters of format detection

## Installation

Install the scripts subproject:

```bash
cd scripts
uv sync
```

Or from the root workspace:

```bash
make scripts-install
```

## Usage

### Interactive Demo

Run the business benefits demonstration:

```bash
make scripts-demo                  # Interactive mode
make scripts-demo-non-interactive  # Non-interactive mode
```

### Test Generation

Generate test cases for demonstration:

```bash
make generate-tests
```

### Testing

Run the scripts tests from the root of the repository:

```bash
make scripts-test
```

## Dependencies

The scripts subproject depends on:

- **importobot** (workspace dependency)
- **matplotlib** - For data visualizations
- **pandas** - For data manipulation
- **numpy** - For numerical operations

## Development

This is a separate uv subproject within the Importobot workspace. It can be developed and tested independently from the main package while maintaining access to the core importobot functionality.
