# Importobot Wiki

This wiki contains all documentation for Importobot.

Importobot converts Zephyr, TestRail, Xray, and TestLink exports into Robot Framework test suites. It was built to automate a manual conversion process that took hours for a single export.

Importobot aims to generate Robot files that require no manual edits after conversion. If a step cannot be converted reliably, it becomes a failing step that quotes the original text, so that it is not mistaken for a passing test.

If you are new to the project, see the [Getting Started](Getting-Started.md) guide.

## Navigation

**User Documentation**
- [Getting Started](Getting-Started.md)
- [User Guide](User-Guide.md)
- [Blueprint Tutorial](Blueprint-Tutorial.md)
- [Usage Examples](Usage-Examples.md)
- [FAQ](FAQ.md)
- [Migration Guide](Migration-Guide.md)
- [Changelog](Changelog.md)

**Technical Documentation**
- [API Reference](API-Reference.md)
- [API Examples](API-Examples.md)
- [Mathematical Foundations](Mathematical-Foundations.md)
- [Whitepaper](Whitepaper.md)
- [Performance Characteristics](Performance-Characteristics.md)
- [Performance Benchmarks](Performance-Benchmarks.md)
- [Architecture Decision Records](architecture/ADR-0001-medallion-architecture.md)

**Development**
- [How to Navigate this Codebase](How-to-Navigate-this-Codebase.md)
- [Contributing](Contributing.md)
- [Deployment Guide](Deployment-Guide.md)
- [Testing](Testing.md)
- [Testing Guidelines](Testing-Guidelines.md)
- [Roadmap](Roadmap.md)

**Security**
- [Security Standards](Security-Standards.md)
- [Key Rotation](Key-Rotation.md)
- [SIEM Integration](SIEM-Integration.md)


## Quick Start

```python
import importobot

# Converts all Zephyr JSON exports in a directory to Robot Framework files.
converter = importobot.JsonToRobotConverter()
result = converter.convert_directory("/zephyr/exports", "/robot/tests")
print(result)
```

## Project Status

[![Test](https://github.com/athola/importobot/actions/workflows/test.yml/badge.svg)](https://github.com/athola/importobot/actions/workflows/test.yml)
[![Lint](https://github.com/athola/importobot/actions/workflows/lint.yml/badge.svg)](https://github.com/athola/importobot/actions/workflows/lint.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

- **Tests**: about 5,000 tests
- **Code quality**: ruff & mypy clean
- **Performance**: about 3 seconds for 1,000 small exports (see [Benchmarks](Performance-Benchmarks.md))
