# Blueprint Tutorial

Blueprints make converted command suites look like the Robot Framework suites you already have. You pass existing suites with `--robot-template`. Importobot learns how they run commands and uses the same layout.

## What is learned

- **Command blocks.** A block starts with `Switch Connection` and runs a command with `Write` or `Execute Command`. Importobot stores its lines under the first word of the command. A later step that runs the same command gets the same lines.
- **Suite setup and teardown.**
- **`Resource` imports.** A `.resource` file in the template folder is imported as well.

When the export holds one test, a template named after its command (`sha256sum.robot` or `sha256sum_task.robot`) or named `command_execution.robot` replaces the whole suite layout.

Templates only apply when every step of the test runs a shell command. If a step uses a browser, an API or a database, Importobot converts the suite without the template and logs a warning.

Variables, page checks and teardown steps of single tests are not learned.

## Example

`templates/hash.robot`:

```robotframework
*** Settings ***
Library    SSHLibrary
Suite Setup    Open Connection    ${HOST}    alias=Host

*** Test Cases ***
Check Hash
    Switch Connection    Host
    Write    sha256sum report.txt
    ${out}=    Read Until Prompt
```

`input.json`:

```json
{
  "testCases": [
    {
      "name": "Hash the file",
      "testScript": {
        "steps": [
          {
            "description": "Hash the report",
            "testData": "command: sha256sum notes.txt",
            "expectedResult": "a digest is printed"
          }
        ]
      }
    }
  ]
}
```

Run the conversion from the folder that contains `templates/`. Templates outside the current folder are refused unless `IMPORTOBOT_ALLOW_EXTERNAL_TEMPLATES=1` is set.

```bash
uv run importobot --robot-template templates/ input.json output.robot
```

Without the template, the step runs on the local machine:

```robotframework
Hash the file
    # Step: Hash the report
    # Test Data: command: sha256sum notes.txt
    # Expected Result: a digest is printed
    Run    sha256sum notes.txt
```

With it, the step uses the connection from the template:

```robotframework
Suite Setup    Open Connection    ${HOST}    alias=Host

*** Test Cases ***
Hash the file
    [Documentation]    Hash the file

    # Hash the report
    Switch Connection    Host
    Write    sha256sum notes.txt
    ${out}=    Read Until Prompt
    Log    Expected: a digest is printed
```

The expected result is only logged. Add an assertion where the test needs one.

## Troubleshooting

- **The output did not change.** Look for the warning "The templates were not applied". If there is none, check that the template contains a `Switch Connection` block with the same command.
- **The run stopped with "Cannot use template".** The message gives the reason, for example a path outside the current folder, a binary file or one above the size limit.
- **A file in a template folder was skipped.** The log gives the same kind of reason. The run continues as long as the folder holds one usable template.
- **The template itself is broken.** Run `robot --dryrun` on it.

## Related Documentation

- [User Guide](User-Guide.md)
- [Blueprint Learning Architecture](architecture/Blueprint-Learning.md)
