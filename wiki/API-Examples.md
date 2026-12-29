# API Examples

Examples of using Importobot from Python. The [API Reference](API-Reference.md) lists what is public.

## Conversion

### Converting a single file

```python
import importobot

converter = importobot.JsonToRobotConverter()
summary = converter.convert_file("zephyr_export.json", "output.robot")

print(f"Output written to {summary['output_file']}")
```

The returned dictionary holds `success`, `input_file` and `output_file`. Problems raise an exception instead of setting `success` to `False`.

### Converting a directory

```python
import importobot

converter = importobot.JsonToRobotConverter()
converter.convert_directory("./exports", "./robot_tests")
```

A file that cannot be converted does not stop the others. Once all files have been tried, a `ConversionError` names each one that failed.

### Converting data you already have

```python
import importobot

converter = importobot.JsonToRobotConverter()
suite = converter.convert_json_data(
    {
        "name": "Login",
        "steps": [
            {
                "step": "Open the login page",
                "test_data": "URL: https://example.com/login",
                "expected": "The page opens",
            }
        ],
    }
)
```

`convert_json_string` does the same for a JSON string.

## Fetching from a test management system

`fetch_all` returns one payload per page. For the settings of each platform, see the [User Guide](User-Guide.md#fetching-data-from-an-api).

### Zephyr

```python
import os

from importobot.integrations.clients import SupportedFormat, get_api_client

client = get_api_client(
    SupportedFormat.ZEPHYR,
    api_url="https://zephyr.example.com",
    tokens=[os.environ["ZEPHYR_TOKEN"]],
    project_name="PROJECT_KEY",
)

pages = list(client.fetch_all())
```

### TestRail

Give the address of the `get_cases` call for your project. TestRail signs in with an email address and an API key.

```python
import os
from pathlib import Path

import importobot
from importobot.integrations.clients import SupportedFormat, get_api_client

client = get_api_client(
    SupportedFormat.TESTRAIL,
    api_url="https://example.testrail.io/index.php?/api/v2/get_cases/12",
    tokens=[os.environ["TESTRAIL_TOKEN"]],
    user=os.environ["TESTRAIL_USER"],
)

converter = importobot.JsonToRobotConverter()
for number, page in enumerate(client.fetch_all(), start=1):
    suite = converter.convert_json_data(page)
    Path(f"testrail_{number}.robot").write_text(suite, encoding="utf-8")
```

### Following progress

`fetch_all` accepts a callback, which receives `items`, `total` (when the platform reports one) and `page`:

```python
def show(**info):
    print(f"Page {info['page']}: {info['items']} items")


for page in client.fetch_all(show):
    ...
```

## Validation

```python
from importobot.api import validation

try:
    validation.validate_json_dict(["not", "a", "dictionary"])
except validation.ValidationError as error:
    print(f"Cannot convert this: {error}")
```

## Suggestions

`suggest_improvements` takes a list of test cases and returns its suggestions as text:

```python
from importobot.api import suggestions

engine = suggestions.GenericSuggestionEngine()
for suggestion in engine.suggest_improvements([{"name": "Login", "steps": []}]):
    print(suggestion)
```

## Error handling

Every Importobot exception derives from `ImportobotError`.

```python
import importobot
from importobot.exceptions import ConversionError, ImportobotError, ValidationError


def convert(input_path: str, output_path: str) -> bool:
    try:
        importobot.JsonToRobotConverter().convert_file(input_path, output_path)
    except ValidationError as error:
        print(f"The input is not usable: {error}")
    except ConversionError as error:
        print(f"The conversion failed: {error}")
    except ImportobotError as error:
        print(f"Importobot stopped: {error}")
    else:
        return True
    return False
```
