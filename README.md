# Importobot

<div align="center">

| | |
| --- | --- |
| Testing | [![Test](https://github.com/athola/importobot/actions/workflows/test.yml/badge.svg)](https://github.com/athola/importobot/actions/workflows/test.yml) [![Lint](https://github.com/athola/importobot/actions/workflows/lint.yml/badge.svg)](https://github.com/athola/importobot/actions/workflows/lint.yml) [![Typecheck](https://github.com/athola/importobot/actions/workflows/typecheck.yml/badge.svg)](https://github.com/athola/importobot/actions/workflows/typecheck.yml) |
| Package | [![PyPI Version](https://img.shields.io/pypi/v/importobot.svg)](https://pypi.org/project/importobot/) [![PyPI Downloads](https://img.shields.io/pypi/dm/importobot.svg)](https://pypi.org/project/importobot/) |
| Meta | [![License](https://img.shields.io/pypi/l/importobot.svg)](https://github.com/athola/importobot/blob/main/LICENSE) [![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/) [![Code style: ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff) [![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv) |

</div>

Convert test case exports from Zephyr, TestRail, Xray and TestLink into Robot
Framework suites, without rebuilding each test by hand.

[Documentation](https://github.com/athola/importobot/wiki) ·
[Changelog](https://github.com/athola/importobot/blob/main/CHANGELOG.md) ·
[Issues](https://github.com/athola/importobot/issues)

## Installation

Importobot needs Python 3.10 or later.

```sh
pip install importobot
```

## Quick Start

Save this Zephyr export as `login.json`:

```json
{
  "testCase": {
    "name": "User can log in",
    "priority": "High",
    "testScript": {
      "type": "STEP_BY_STEP",
      "steps": [
        {
          "description": "Click the login button",
          "testData": "button: id=login",
          "expectedResult": "The start page opens"
        },
        {
          "description": "Verify the page shows the greeting",
          "testData": "text: Welcome",
          "expectedResult": "Welcome is displayed"
        }
      ]
    }
  }
}
```

Convert it:

```sh
importobot login.json login.robot
```

`login.robot` now contains:

```robotframework
*** Settings ***
Documentation    Converted test case
Library    SeleniumLibrary

*** Test Cases ***

User can log in
    [Tags]    High
    # Step: Click the login button
    # Test Data: button: id=login
    # Expected Result: The start page opens
    Click Button    login
    # Step: Verify the page shows the greeting
    # Test Data: text: Welcome
    # Expected Result: Welcome is displayed
    SeleniumLibrary.Page Should Contain    Welcome
```

Two rules explain this output:

- A step that acts, such as "Click", usually keeps its expected result **only as
  a comment**, so the test can pass without checking it. A step worded as a
  check, such as "Verify", becomes an assertion.
- A step that cannot be converted becomes a `Fail` line, so the test fails until
  you complete it.

Review the suites before you rely on them.

## Usage

| Task | Command or call |
| --- | --- |
| Convert one file | `importobot export.json output.robot` |
| Convert a directory | `importobot --directory ./exports --output ./converted` |
| Fetch from an API and convert | `importobot --fetch-format testrail ...` ([options](https://github.com/athola/importobot/wiki/User-Guide#fetching-data-from-an-api)) |
| Map your own field names | `importobot --input-schema fields.md export.json output.robot` ([schema files](https://github.com/athola/importobot/wiki/User-Guide#mapping-custom-field-names)) |
| Reuse shell command steps from existing suites | `importobot --robot-template templates/ export.json output.robot` ([tutorial](https://github.com/athola/importobot/wiki/Blueprint-Tutorial)) |

The same conversions are available from Python:

```python
import importobot

converter = importobot.JsonToRobotConverter()
converter.convert_file("login.json", "login.robot")
converter.convert_directory("./exports", "./converted")
```

Input files must be JSON. Importobot detects the format, and keeps names,
priorities and step texts so that you can trace each line to its source.
Converting 1,000 small exports takes about 3 seconds on a laptop
([how this was measured](https://github.com/athola/importobot/wiki/Performance-Benchmarks)).

## Optional Extras

| Extra | Contents |
| --- | --- |
| `importobot[security]` | [Encryption of API tokens](https://github.com/athola/importobot/wiki/User-Guide#credentials-and-template-scanning), with keyring support |
| `importobot[enterprise]` | [Key rotation](https://github.com/athola/importobot/wiki/Key-Rotation), an [interface for SIEM connectors](https://github.com/athola/importobot/wiki/SIEM-Integration) and compliance scoring. The Splunk, Elastic and key-store classes are stand-ins: they write to the log or keep data in memory. |

## Documentation

| Page | Read it to |
| --- | --- |
| [Getting Started](https://github.com/athola/importobot/wiki/Getting-Started) | Set up a source checkout and run a first conversion |
| [User Guide](https://github.com/athola/importobot/wiki/User-Guide) | Look up command-line options, API access and field mapping |
| [Migration Guide](https://github.com/athola/importobot/wiki/Migration-Guide) | Upgrade. Suites from 0.1.4 or earlier [need a new conversion](https://github.com/athola/importobot/wiki/Migration-Guide#convert-your-suites-again). |
| [API Reference](https://github.com/athola/importobot/wiki/API-Reference) | Use the Python API and the environment variables |
| [Security Standards](https://github.com/athola/importobot/wiki/Security-Standards) | Learn the security rules for contributions |
| [How to Navigate this Codebase](https://github.com/athola/importobot/wiki/How-to-Navigate-this-Codebase) | Find your way in the source |
| [Decision records](https://github.com/athola/importobot/blob/main/wiki/architecture/) | See why the design is as it is |
| [Roadmap](https://github.com/athola/importobot/wiki/Roadmap) | See what is planned |

## Contributing

Issues and pull requests are welcome. The
[Contributing Guide](https://github.com/athola/importobot/wiki/Contributing) describes the setup and the workflow.

## License

[BSD 2-Clause](https://github.com/athola/importobot/blob/main/LICENSE)
