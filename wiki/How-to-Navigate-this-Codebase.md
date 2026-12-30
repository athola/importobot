# How to Navigate this Codebase

This guide explains the Importobot codebase, its layered architecture, and key modules. The project exposes core functionality through a small public API and keeps internal modules private to ensure stability.

```
src/importobot/
├── __init__.py              # Public API for library usage.
├── api/                     # Stable API for external integrations.
├── core/                    # Internal conversion logic.
├── medallion/               # Format detection and raw data storage.
├── utils/                   # General utility functions.
├── services/                # Connects different services and modules.
├── integrations/            # Clients for the APIs of Zephyr, TestRail, Xray and TestLink.
├── security/                # Credentials, secure memory and scanners.
├── data/                    # Intent patterns and templates.
├── config.py                # Settings and environment variables.
├── context.py               # One set of services for each thread.
├── telemetry.py             # Optional cache statistics.
├── caching/                 # Deprecated, removed in 0.2.0.
├── cli/                     # CLI entry point and logic.
└── exceptions.py            # Custom exception classes.
```

## Public API

The public API is the intended entry point for using Importobot as a Python library.

### `src/importobot/__init__.py`

This file exposes the main `JsonToRobotConverter` class. Its public interface is kept small to minimize breaking changes between releases.

### `src/importobot/api/`

This module provides a stable, documented API for deeper integrations, like CI/CD pipelines or custom validation scripts.

## Core Conversion Engine

The `core/` directory holds the internal conversion logic. Its modules are not considered part of the public API and may change between releases.

- `engine.py`: Assembles and executes the steps of the conversion process.
- `parsers.py`: Parses different JSON export formats into a standardized internal model.
- `source_formats.py`: Recognises the layout of each export.
- `keyword_generator.py`: Translates the internal representation of test steps into Robot Framework keywords.

## Medallion Architecture

This package detects the format of an export and stores it with its lineage. It is separate from conversion: the CLI and `JsonToRobotConverter` never call it. Only the first layer is built:

- **Bronze Layer (Ingestion):** Ingests the raw JSON export and detects its format (e.g., Zephyr, Xray).
- **Silver Layer (Standardization):** Planned. It reports `PENDING`.
- **Gold Layer (Generation):** Planned. It reports `PENDING`.

See [Layer Interactions](architecture/Layer-Interactions.md) for both paths.

## Other Key Directories

- **`utils/`**: Contains shared helper functions, such as file I/O and data manipulation routines, used across multiple modules.
- **`services/`**: Connects other parts of the application. For example, `services/data_ingestion_service.py` passes data through the security gateway into the Bronze layer.
- **`cli/`**: Implements the command-line interface using Python's `argparse`. This is the entry point for the `importobot` command.
- **`exceptions.py`**: Defines custom exception classes, allowing for specific error handling throughout the application.

The keyword a step gets depends on its wording. `src/importobot/data/intent_patterns.yaml` holds the patterns, and `core/keywords/generators/` writes the keywords.

`src/importobot_enterprise/` is a second package for key rotation, compliance scoring and the SIEM interface. The `scripts/` folder holds demos, benchmarks and generators.

## Test Structure

The `tests/` directory is organized by testing type. The tests serve as living documentation for how components are expected to behave.

- **`unit/`**: Tests for individual functions and classes in isolation.
- **`invariant/`**: Property-based tests of rules that hold for every input.
- **`integration/`**: Tests that verify workflows between multiple components, such as converting a file and checking the output.
- **`performance/`**: Tests that critical code paths stay fast. The `asv` benchmarks are in `benchmarks/`.
- **`generative/`**: Tests with generated API answers, templates, records and SSH steps.

## Learning the Codebase

A good way to learn the codebase is to trace the data flow of a conversion:

1.  Start with the public API in `src/importobot/__init__.py`. See how it's used in the [Getting Started](Getting-Started.md) guide.
2.  Follow the call into `core/engine.py` to see how the conversion is managed.
3.  See `core/source_formats.py` and `core/parsers.py` for how each export is read, and `core/keyword_generator.py` for how steps become keywords.
4.  Examine the `tests/` for the corresponding modules to see concrete examples of their behavior.

### How to...

- **...add support for a new test management system?**
  1. Teach the converter the layout in `core/source_formats.py` and, for new field names, `core/parsers.py`. Without this step the format is detected but not converted.
  2. Create a format definition in `medallion/bronze/formats/` so that it is detected.
  3. Update `medallion/bronze/evidence_collector.py` if the format needs new signals.
  4. Write tests in `tests/unit/medallion/bronze/`, and one in `tests/integration/` that converts a real export.

- **...understand the Robot Framework code generation?**
  1. Start with `core/keyword_generator.py`.
  2. Examine the domain-specific generators in `core/keywords/generators/`.

## Related Documentation

- [Getting Started](Getting-Started.md)
- [Mathematical Foundations](Mathematical-Foundations.md)
- [Architecture Decision Records](architecture/ADR-0001-medallion-architecture.md)
