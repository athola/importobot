# User Guide

This guide covers the command line, fetching from an API, and field names. For Python, see the [API Reference](API-Reference.md) and the [Usage Examples](Usage-Examples.md).

## Command Line

```bash
uv run importobot INPUT OUTPUT [options]
```

`INPUT` is a JSON file, a directory, or a quoted pattern such as `"exports/*.json"`. `OUTPUT` is a `.robot` file, or a directory when there is more than one input.

| Option | Meaning |
| --- | --- |
| `--files FILE [FILE ...]` | Convert these files. Use instead of `INPUT`. |
| `--directory DIR` | Convert every JSON file below `DIR`. Use instead of `INPUT`. |
| `--output PATH` | Output file or directory. Use instead of `OUTPUT`. |
| `--no-suggestions` | Do not print suggestions after a conversion. |
| `--apply-suggestions` | Convert an improved copy, which is saved as `<input>_improved.json` beside the input. Works for one file. |
| `--robot-template PATH` | Follow the style of your suites. Repeatable. See the [Blueprint Tutorial](Blueprint-Tutorial.md). |
| `--input-schema PATH` | Read a field guide. It does not change the conversion yet. See [Mapping Custom Field Names](#mapping-custom-field-names). |

The options for fetching are listed [below](#fetching-data-from-an-api).

The exit code is 0 when everything was converted, 1 when something failed, and 2 when the options do not fit together.

## Supported Input Formats

Importobot can process files or API responses from:

- Zephyr (JSON)
- JIRA/Xray (JSON)
- TestLink (JSON)
- TestRail (API Payloads)
- Custom formats via Python dictionaries

## Fetching Data from an API

Instead of using a local file, Importobot can fetch test data directly from a test management tool's API.

### CLI Usage

```bash
# Fetch from TestRail and convert
uv run importobot \
    --fetch-format testrail \
    --api-url "https://testrail.example/index.php?/api/v2/get_cases/42" \
    --api-user automation@example.com \
    --tokens api-token-value \
    --project QA \
    --output suite.robot
```

| Option | Environment variable | Meaning |
| --- | --- | --- |
| `--fetch-format` | none | `zephyr`, `testrail`, `jira_xray` or `testlink` |
| `--api-url` | `IMPORTOBOT_<FORMAT>_API_URL` | Address of the API |
| `--tokens` | `IMPORTOBOT_<FORMAT>_TOKENS` | Tokens, separated by commas |
| `--api-user` | `IMPORTOBOT_<FORMAT>_API_USER` | User name. TestRail needs one. |
| `--project` | `IMPORTOBOT_<FORMAT>_PROJECT` | Project key, name or number |
| `--input-dir` | `IMPORTOBOT_API_INPUT_DIR` | Where the fetched data is saved (default: current directory) |
| `--insecure` | `IMPORTOBOT_<FORMAT>_INSECURE` | Do not check the TLS certificate |
| `--max-concurrency` | `IMPORTOBOT_API_MAX_CONCURRENCY` | Accepted, but has no effect yet: pages are fetched one at a time |

Replace `<FORMAT>` with the format in capitals, for example `IMPORTOBOT_JIRA_XRAY_TOKENS`. An option wins over its variable. Prefer the variable for tokens, because other users of the machine can see command-line arguments.

### Programmatic Usage

```python
import os
from importobot.integrations.clients import get_api_client, SupportedFormat

client = get_api_client(
    SupportedFormat.ZEPHYR,
    api_url="https://zephyr.example.com",
    tokens=[os.environ["ZEPHYR_TOKEN"]],
    project_name="ENG-QA",
)

for page in client.fetch_all():
    process_page(page)
```

## Mapping Custom Field Names

If your export file uses custom field names (e.g., `Test_Title` instead of `name`), a schema file describes how your names relate to the standard fields.

> **Status:** the schema files are read, but they do not change the conversion
> yet. Importobot prints a warning when the option is used. Rename custom fields
> in the export, for example `Test_Title` to `name`, before you convert.

### Example Schema File (`docs/field_guide.md`)

```markdown
# Field Guide

- **Title**: Maps to `name`
- **Description**: Maps to `description`
- **Steps**: Maps to `steps`
```

### CLI Usage

```bash
uv run importobot \
  --input-schema docs/field_guide.md \
  custom_export.json \
  converted.robot
```

## How Steps Are Converted

- **A step that acts**, such as "Click the login button", becomes a keyword. Its expected result usually stays in the suite only as a comment, so the test can pass without checking it.
- **A step worded as a check**, such as "Verify the page shows the greeting" with the test data `text: Welcome`, becomes an assertion.
  Put the text to look for in quotes. "Page contains 'Welcome'" checks for `Welcome`, and "Page contains 'Welcome' and 'Log out'" makes two checks. Without quotes, the whole expected result is looked for.
- **A step that cannot be converted** becomes a `Fail` line with its text.

If an expected result matters, add an assertion to the suite, or write the check as a step of its own before you export the test.

## Credentials and Template Scanning

These features are for your own Python code. The command line does not use them.

`CredentialManager` encrypts API tokens before you store them. It needs the security extra and a key:

```sh
pip install 'importobot[security]'
export IMPORTOBOT_ENCRYPTION_KEY="$(openssl rand -base64 32)"
```

`TemplateSecurityScanner` finds credentials in Robot templates. Importobot does not scan templates by itself, so call the scanner before you pass a template to `--robot-template`.

```python
import os

from importobot.security import CredentialManager, TemplateSecurityScanner

manager = CredentialManager()
encrypted = manager.encrypt_credential(os.environ["ZEPHYR_TOKEN"])
plain = manager.decrypt_credential(encrypted)

report = TemplateSecurityScanner().scan_template_file("templates/login.robot")
if not report.is_safe:
    raise SystemExit(report.issues)
```

[Key Rotation](Key-Rotation.md) explains how to replace the key, and the [API Reference](API-Reference.md#environment-variables) lists the variables.

## Other Features

- **Automatic Library Imports**: Importobot detects keywords in test steps (e.g., `Open Browser`, `Execute Command`) and automatically adds the corresponding `Library` statements (e.g., `SeleniumLibrary`, `SSHLibrary`) to the generated Robot Framework file.
- **Automatic Format Detection**: When you provide a file, Importobot automatically detects its format (e.g., Zephyr, Xray). This means you don't have to specify the format manually for file-based conversions.
