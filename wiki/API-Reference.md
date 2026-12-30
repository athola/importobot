# API Reference

This document serves as the reference for Importobot's public API. All components described here are officially supported; modules under `importobot.core.*` or `importobot.medallion.*` are considered internal and private.

For practical demonstrations, refer to [API Examples](API-Examples.md), which illustrates detailed usage patterns for the latest features.

## API Overview

Importobot's API is structured into two primary layers:

1.  **`importobot`**: The core package, encompassing the main `JsonToRobotConverter` class, global configuration settings, and custom exceptions.
2.  **`importobot.api`**: A collection of modules tailored for advanced use cases, including CI/CD integration, custom validation, and experimental features.

The public API surface maintains stability across releases. Internal modules (e.g., `core`, `medallion`) are subject to change. All public APIs include comprehensive type hints for enhanced IDE support.

## Primary Interface

### `importobot`

The main `importobot` package provides the following core components:

-   **`JsonToRobotConverter`**: The central class for converting test exports. Key methods include:
    -   `convert_json_string(json_string: str) -> str`: Converts a JSON string to a Robot Framework string.
    -   `convert_json_data(json_data: dict) -> str`: Converts already parsed JSON to a Robot Framework string.
    -   `convert_file(input_file: str, output_file: str) -> dict[str, Any]`: Converts one file. Returns `success`, `input_file` and `output_file`.
    -   `convert_directory(input_dir: str, output_dir: str) -> dict[str, Any]`: Converts every `.json` file below a directory. Returns `success`, `input_dir` and `output_dir`. Files that fail do not stop the others; one `ConversionError` at the end names them all.

### `importobot.config`

This module provides access to global configuration settings:

-   `MAX_JSON_SIZE_MB`: Defines the maximum size (in MB) of a JSON file that can be processed.
-   `TEST_SERVER_URL`: Put before addresses that start with `/` in generated browser steps. A step without an address opens `${URL}`.
-   `TEST_SERVER_PORT`: The default port, 8000. It does not follow a changed URL.
-   `CHROME_OPTIONS`: A set of options for configuring the headless Chrome browser, primarily used in testing.

### `importobot.exceptions`

This module defines all custom exceptions raised by Importobot:

-   `ImportobotError`: The base class for all Importobot-specific exceptions.
-   `ValidationError`: Raised when input data fails validation checks.
-   `ConversionError`: Raised when an error occurs during the conversion process.
-   `ParseError`: Raised when an input file cannot be parsed.
-   `FileNotFound`: Raised when a specified file does not exist. It is also a built-in `FileNotFoundError`, so either name catches it.
-   `FileAccessError`: Raised when a file cannot be accessed due to permissions or other issues.
-   `SuggestionError`: Raised when an error occurs within the suggestion engine.
-   `ConfigurationError`: Raised when the application's configuration is invalid.
-   `SecurityError`: Raised when a security check fails, such as an invalid credential.

## Advanced API Utilities (`importobot.api`)

### `importobot.api.converters`

This module provides advanced conversion engines for integration purposes.

```python
from importobot.api import converters

# Access to advanced conversion engine
engine = converters.GenericConversionEngine()
robot_text = engine.convert(test_data)

# Direct access to main converter
converter = converters.JsonToRobotConverter()
```

#### Classes

**`GenericConversionEngine`**
-   Takes parsed JSON and returns Robot Framework text.
-   Used internally by `JsonToRobotConverter`.

### `importobot.api.validation`

This module offers utilities for CI/CD and general data validation.

```python
from importobot.api import validation

# Validate JSON structure before conversion
validation.validate_json_dict(test_data)

# Security validation for file paths
validation.validate_safe_path(output_path)
```

#### Functions

**`validate_json_dict(data: Any) -> dict[str, Any]`**
-   Checks that the data is a dictionary and returns it.
-   Raises `ValidationError` otherwise. It does not look for test case fields.

**`validate_safe_path(path: str) -> str`**
-   Prevents directory traversal attacks.
-   Validates the security of file paths.
-   Returns a sanitized path.

**`ValidationError`**
-   The exception class for validation failures.
-   Provides detailed error messages.
-   Used throughout the validation pipeline.

### `importobot.api.suggestions`

This module provides a suggestion engine for quality assurance, designed to handle ambiguous test cases.

```python
from importobot.api import suggestions

# Handle problematic test cases
engine = suggestions.GenericSuggestionEngine()
fixes = engine.suggest_improvements(ambiguous_test_data)
```

#### Classes

**`GenericSuggestionEngine`**
-   Analyzes problematic test cases.
-   Provides suggestions for improvements.
-   Handles ambiguous or incomplete test data.

## API Client Error Handling

Importobot's HTTP clients (for Zephyr, TestRail, Jira/Xray, TestLink), which inherit from `BaseAPIClient`, raise standard Python exceptions upon request failures.

-   `requests.HTTPError`: Raised by `response.raise_for_status()` for non-success status codes. Inspect `err.response.status_code` and `err.response.text` for remediation guidance.
-   `RuntimeError("Exceeded retry budget ...")`: Raised after the client exhausts its retry budget (default: 3 retries). Implement a custom retry loop for a longer budget.
-   `ValueError("Unsupported fetch format ...")`: Raised by `get_api_client` if the provided `SupportedFormat` is not mapped to a client, or if an unsupported HTTP method is invoked.
-   Standard `requests` exceptions (`ConnectionError`, `Timeout`, etc.): These exceptions are propagated for network issues occurring before a response is returned.

```python
import logging
import os
import requests
from importobot.exceptions import ConfigurationError
from importobot.integrations.clients import get_api_client, SupportedFormat

logger = logging.getLogger(__name__)

client = get_api_client(
    SupportedFormat.ZEPHYR,
    api_url="https://zephyr.example.com",
    tokens=[os.environ["ZEPHYR_TOKEN"]],
    user=None,
    project_name="ENG-QA",
    project_id=None,
    max_concurrency=5,
    verify_ssl=True,
)

try:
    for page in client.fetch_all():
        process_page(page)
except requests.HTTPError as err:
    logger.error(
        "Zephyr API request %s failed with %s",
        err.request.url,
        err.response.status_code,
    )
    raise
except RuntimeError as retry_err:
    logger.warning("Importobot exhausted built-in retries for %s", client.api_url)
    raise
except ValueError as config_err:
    raise ConfigurationError(f"Misconfigured API client: {config_err}") from config_err
```

> Tip: Only disable TLS verification (`verify_ssl=False`) in trusted development environments. Importobot logs a warning whenever verification is turned off.


## Version Stability Promise

Importobot adheres to a Pandas-style API evolution model:

-   **Public API Stability**: Modules under `importobot.*` and `importobot.api.*` are guaranteed stable.
-   **Internal Implementation**: Core modules may be refactored without impacting the public API.
-   **Deprecation Warnings**: Breaking changes are accompanied by deprecation warnings and migration guidance.
-   **Semantic Versioning**: Versioning follows Major.Minor.Patch conventions, providing clear upgrade paths.

## Environment Variables

Configuration can be customized using environment variables:

-   `IMPORTOBOT_TEST_SERVER_URL`: Sets `TEST_SERVER_URL` (default: "http://localhost:8000").
-   `IMPORTOBOT_MAX_JSON_SIZE_MB`: Sets the maximum JSON file size in MB (default: "10").

Example:
```bash
export IMPORTOBOT_MAX_JSON_SIZE_MB=50
export IMPORTOBOT_TEST_SERVER_URL=https://testing.example.com
```

## Migration from Internal APIs

If you were previously accessing internal modules directly, please update your imports to use the public API:

```python
#  Old internal access (will break)
from importobot.core.engine import GenericConversionEngine
from importobot.utils.validation import validate_json_dict

#  New public API (stable)
from importobot.api import converters, validation

engine = converters.GenericConversionEngine()
validation.validate_json_dict(data)
```

## Type Hints & IDE Support

The API includes comprehensive type hints for enhanced IDE support and static analysis:

```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from importobot.api import suggestions

# IDE autocomplete and type checking work correctly
engine: suggestions.GenericSuggestionEngine = ...
```


## Performance Considerations

-   **Bulk Operations**: For processing hundreds or thousands of files, use `convert_directory()`.
-   **Memory Management**: Input larger than `IMPORTOBOT_MAX_JSON_SIZE_MB` is refused.
-   **Sequential Processing**: `convert_directory()` converts one file at a time. Start several processes to use more cores.
-   **Error Recovery**: Individual file failures do not halt batch processing, ensuring robust operation.
-   **Bayesian Calculations**: Confidence scoring is O(1) per evaluation, with optional Monte Carlo sampling available for uncertainty quantification.
