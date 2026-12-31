"""Steps never become the opposite of what they say, and never vanish."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from robot.api import ExecutionResult
from robot.run import run  # type: ignore[import-untyped]

from importobot import JsonToRobotConverter
from importobot.core.keywords.generators.api_keywords import APIKeywordGenerator
from importobot.core.keywords.generators.builtin_keywords import BuiltInKeywordGenerator
from importobot.core.keywords.generators.database_keywords import (
    DatabaseKeywordGenerator,
)
from importobot.core.keywords.generators.file_keywords import FileKeywordGenerator
from importobot.core.keywords.generators.ssh_keywords import SSHKeywordGenerator
from importobot.core.keywords.generators.web_keywords import WebKeywordGenerator

Step = tuple[str, str, str]
UNCONVERTED = "Fail    Step not converted: "


def _convert(step: Step) -> str:
    text, data, expected = step
    fields = {"step": text, "testData": data, "expectedResult": expected}
    case = {"name": "Example", "steps": [fields]}
    return JsonToRobotConverter().convert_json_data({"testCases": [case]})


def _keywords(step: Step) -> list[str]:
    """Return the keyword lines generated for the step, without comments."""
    body = _convert(step).split("*** Test Cases ***", 1)[1]
    lines = (line.strip() for line in body.splitlines()[1:] if line.startswith(" "))
    return [line for line in lines if not line.startswith(("#", "["))]


def _run(content: str, folder: Path, *, dryrun: bool = False) -> list[str]:
    """Return the messages of the failed tests and the errors of the suite."""
    suite, output = folder / "suite.robot", folder / "output.xml"
    suite.write_text(content, encoding="utf-8")
    console = io.StringIO()
    run(
        str(suite),
        dryrun=dryrun,
        output=str(output),
        log=None,
        report=None,
        stdout=console,
        stderr=console,
    )
    result = ExecutionResult(str(output))
    failed = [test.message for test in result.suite.all_tests if not test.passed]
    return failed + [error.message for error in result.errors]


NEGATED: list[tuple[Step, str]] = [
    (
        ("Verify file does not exist", "path: /srv/a.txt", ""),
        "File Should Not Exist    /srv/a.txt",
    ),
    (
        ("Verify the file no longer exists", "/srv/a.txt", ""),
        "File Should Not Exist    /srv/a.txt",
    ),
    (
        ("Verify the file isn't there", "a.txt", ""),
        "File Should Not Exist    a.txt",
    ),
    (("Verify file absent", "a.txt", ""), "File Should Not Exist    a.txt"),
    (("The file should not exist", "a.txt", ""), "File Should Not Exist    a.txt"),
    (
        ("Verify the deleted file /srv/a.txt does not exist", "", ""),
        "File Should Not Exist    /srv/a.txt",
    ),
    (("Verify file does not exist", "", ""), "File Should Not Exist    ${FILE_PATH}"),
    (
        ("Check the file", "path: a.txt", "The file does not exist"),
        "File Should Not Exist    a.txt",
    ),
    (
        ("Verify file does not exist over ssh", "path: /srv/a.txt", ""),
        "SSHLibrary.File Should Not Exist    /srv/a.txt",
    ),
    (
        ("Verify the directory does not exist", "path: /srv/new", ""),
        "Directory Should Not Exist    /srv/new",
    ),
    (
        ("Verify the error message is not displayed", "Invalid password", ""),
        "SeleniumLibrary.Page Should Not Contain    Invalid password",
    ),
    (
        ("Verify the error message isn't displayed", "text: Oops, user: bob", ""),
        "SeleniumLibrary.Page Should Not Contain    Oops",
    ),
    (
        ("Verify 'Oops' should not be visible", "user: bob", ""),
        "SeleniumLibrary.Page Should Not Contain    Oops",
    ),
    (
        ("Verify the page no longer contains the text", "message: Oops", ""),
        "SeleniumLibrary.Page Should Not Contain    Oops",
    ),
    # Neither sentence is on the page, so looking for it would always succeed
    (
        ("Verify the error is not displayed", "user: bob", "No error is displayed"),
        "SeleniumLibrary.Page Should Not Contain    ${UNEXPECTED_TEXT}",
    ),
    (
        ("Verify the login page", "", 'The error "Oops" is not displayed'),
        "SeleniumLibrary.Page Should Not Contain    Oops",
    ),
    (
        ("Verify the button is not visible", "element: id=save", ""),
        "SeleniumLibrary.Element Should Not Be Visible    id=save",
    ),
    (
        ("Verify the button does not exist", "locator: id=save", ""),
        "SeleniumLibrary.Page Should Not Contain Element    id=save",
    ),
    (
        ("Verify the field does not contain", "element: id=name, text: Bob", ""),
        "SeleniumLibrary.Element Should Not Contain    id=name    Bob",
    ),
    (
        ("Verify output does not contain text", "container: abc, text: x", ""),
        "Should Not Contain    abc    x",
    ),
    (
        ("Assert the list does not contain it", "list: abc", "x"),
        "Should Not Contain    abc    x",
    ),
    (
        ("The name should not start with it", "string: abc", "x"),
        "Should Not Start With    abc    x",
    ),
    (
        ("The name should not end with it", "string: abc", "x"),
        "Should Not End With    abc    x",
    ),
    (
        ("The name should not match it", "string: abc", "x*"),
        "Should Not Match    abc    x*",
    ),
    (
        ("Verify the user is not found", "sql: SELECT * FROM users", ""),
        "Check Row Count    SELECT * FROM users    ==    0",
    ),
    (
        ("Verify the file was deleted", "a.txt", ""),
        "File Should Not Exist    a.txt",
    ),
    (
        ("Verify the user is removed", "bob", ""),
        "SeleniumLibrary.Page Should Not Contain    bob",
    ),
    (
        ("Ensure logs/a.txt no longer exists", "", ""),
        "File Should Not Exist    logs/a.txt",
    ),
    (
        ("Verify the text", "abc", 'The text does not contain "x"'),
        "SeleniumLibrary.Page Should Not Contain    x",
    ),
    (
        ("Verify the text", "abc", "The text does not contain x"),
        "SeleniumLibrary.Page Should Not Contain    ${UNEXPECTED_TEXT}",
    ),
    (
        ("The page should not contain it", "Oops", ""),
        "SeleniumLibrary.Page Should Not Contain    Oops",
    ),
    (
        ("The error should not be shown", "Oops", ""),
        "SeleniumLibrary.Page Should Not Contain    Oops",
    ),
]


@pytest.mark.parametrize(("step", "expected"), NEGATED, ids=str)
def test_negated_checks_stay_negated(step: Step, expected: str, tmp_path: Path) -> None:
    """The keyword fails when the thing that must be absent is there."""
    assert _keywords(step) == [expected]
    assert _run(_convert(step), tmp_path, dryrun=True) == []


def test_negated_checks_use_the_mobile_library(tmp_path: Path) -> None:
    """Appium has its own names for the same checks."""
    steps = [
        ("Verify the error is not displayed on the android app", "text: Oops"),
        ("Verify the button is not visible", "element: id=save"),
        ("Verify the button does not contain it", "element: id=save, text: x"),
    ]
    case = {"name": "T", "steps": [{"step": s, "testData": d} for s, d in steps]}
    content = JsonToRobotConverter().convert_json_data({"testCases": [case]})

    assert "    AppiumLibrary.Page Should Not Contain Text    Oops\n" in content
    assert "    AppiumLibrary.Page Should Not Contain Element    id=save\n" in content
    assert (
        "    AppiumLibrary.Element Should Not Contain Text    id=save    x\n" in content
    )
    assert _run(content, tmp_path, dryrun=True) == []


@pytest.mark.parametrize(
    "step",
    [
        ("Do not click the Save button", "", ""),
        ("Don't delete the file", "a.txt", ""),
        ("Click Save but do not close the browser", "", ""),
        ("Verify the user is not able to log in", "bob", ""),
        ("Verify the user cannot remove the file", "a.txt", ""),
        ("Verify the title is displayed and the error is not displayed", "x", ""),
        ("Verify the menu is not visible unless logged in", "x", ""),
        ("Verify the file does not contain errors", "a.txt", ""),
        ("Verify file exists", "a.txt", "The file does not exist"),
        ("Verify response status is not 500", "", ""),
        ("Check the length is not 5", "item: abc", "3"),
        ("Query and verify nothing is returned", "sql: SELECT 1, table: a", ""),
        ("Verify error when the file does not exist", "a.txt", ""),
        ("Verify the message for a user that does not exist", "bob", ""),
        ("Wait 5 seconds and juggle", "", ""),
        ("Wait for the confirmation email", "", ""),
        ("The value should not be shown in the log", "Oops", ""),
        ("Do something nobody has heard of", "", ""),
        ("Monitor the performance", "", ""),
        ("Unknown remote operation", "", ""),
    ],
    ids=lambda step: step[0],
)
def test_steps_without_a_safe_conversion_fail(step: Step) -> None:
    """The step stays visible in the results instead of passing."""
    assert _keywords(step) == [UNCONVERTED + step[0]]
    assert f"    # Step: {step[0]}\n" in _convert(step)


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (
            ("Verify not only the title is displayed", "", "Welcome"),
            "SeleniumLibrary.Page Should Contain    Welcome",
        ),
        (
            ("Verify the message", "", "User does not exist"),
            "SeleniumLibrary.Page Should Contain    User does not exist",
        ),
        (
            ('Verify the message "File not found" is displayed', "", "File not found"),
            "SeleniumLibrary.Page Should Contain    File not found",
        ),
        (
            ("Enter a username that does not exist", "nobody", ""),
            "SeleniumLibrary.Input Text    id=username    nobody",
        ),
        (
            ("Verify the item can be removed", "Remove", ""),
            "SeleniumLibrary.Page Should Contain    Remove",
        ),
        (
            ("Click the 'Do not ask again' button", "", ""),
            "Click Button    Do not ask again",
        ),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else "",
)
def test_other_uses_of_not_are_no_negation(step: Step, expected: str) -> None:
    """Quoted text, messages and descriptions of data may contain a negation."""
    assert _keywords(step) == [expected]


@pytest.mark.parametrize(
    ("expected", "texts"),
    [
        ("Page contains 'Welcome'", ["Welcome"]),
        ('The page should contain the text "Hello, world".', ["Hello, world"]),
        ("'Welcome' is displayed", ["Welcome"]),
        ("The success message 'Saved' is shown on the page", ["Saved"]),
        ("Text “Welcome” is visible", ["Welcome"]),
        ("Message 'Saved' appears after 'Submit' is clicked", ["Saved"]),
        ("'Welcome'", ["Welcome"]),
        ("Page contains 'File not found'", ["File not found"]),
        ("Page shows 'It's done'", ["It's done"]),
        ("Page shows 'A', 'B' and 'C'", ["A", "B", "C"]),
        ("Page contains 'costs ${5}'", ["costs ${5}"]),
    ],
)
def test_page_checks_look_for_the_quoted_text(expected: str, texts: list[str]) -> None:
    """The words around the quotation are not on the page.

    GIVEN an expected result that says a quoted text is shown
    WHEN the step is converted
    THEN each quoted text is looked for, without the sentence around it
    """
    assert _keywords(("Verify the page", "", expected)) == [
        f"SeleniumLibrary.Page Should Contain    {text}" for text in texts
    ]


@pytest.mark.parametrize(
    "expected",
    [
        "Welcome",
        "User 'bob' was created",
        "Welcome 'bob' appears",
        "It's Bob's page",
        "Page contains 'A' or 'B'",
        "Page contains 'A' and the footer",
        "Page contains 'A' but the menu is hidden",
    ],
)
def test_other_expected_results_are_looked_for_as_they_are(expected: str) -> None:
    """A part of the text would pass when the rest is missing.

    GIVEN an expected result that is a message, or says more than what is shown
    WHEN the step is converted
    THEN the check looks for all of it
    """
    assert _keywords(("Verify the page", "", expected)) == [
        f"SeleniumLibrary.Page Should Contain    {expected}"
    ]


def test_every_text_of_a_negated_check_is_denied() -> None:
    """One line that stays positive would pass when the product is broken.

    GIVEN a check that a string does not contain something, and two texts
    WHEN the step is converted
    THEN the keyword for each text is a negated one
    """
    step = ("Assert does not contain", "string: abc", "“x” and “y”")

    assert _keywords(step) == [
        "Should Not Contain    abc    x",
        "Should Not Contain    abc    y",
    ]


@pytest.mark.parametrize(
    ("step", "keyword"),
    [
        (
            ("Verify the field", "element: id=msg", "Shows 'Saved'"),
            "SeleniumLibrary.Element Should Contain    id=msg    Saved",
        ),
        (
            ("Verify the list contains the item", "container: ${out}", "'a' is shown"),
            "Should Contain    ${out}    a",
        ),
        (
            ("Assert contains", "[1, 2]", "List contains '1'"),
            "Should Contain    [1, 2]    1",
        ),
        (
            ("Verify the screen", "platformName: Android", "Screen shows 'Home'"),
            "AppiumLibrary.Page Should Contain Text    Home",
        ),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else "",
)
def test_other_text_checks_use_the_quoted_text(step: Step, keyword: str) -> None:
    """Elements, containers and mobile screens are checked like a page."""
    assert _keywords(step) == [keyword]


@pytest.mark.parametrize(
    "step",
    ["No operation", "Do nothing", "Wait 5 seconds", "Wait for the page to load"],
)
def test_steps_that_only_wait_still_pass(step: str) -> None:
    """There is nothing to convert in these."""
    assert _keywords((step, "", "")) == ["No Operation"]


def test_step_to_stop_ssh_logging_explains_itself() -> None:
    """SSHLibrary stops logging on its own; the step has nothing to do."""
    assert _keywords(("Disable SSH logging", "", "")) == [
        "No Operation  # SSHLibrary has no keyword to stop SSH logging"
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Juggle  three   #1 balls",
        r"Juggle C:\new\table",
        "Juggle ${balls} @{x} &{y} %{HOME} {z}",
        "Juggle a=b    msg=c",
        "Juggle ${{1 + 1}}",
    ],
)
def test_failing_step_shows_the_original_text(text: str, tmp_path: Path) -> None:
    """The message is one literal argument, whatever the step contains."""
    assert _run(_convert((text, "", "")), tmp_path) == [f"Step not converted: {text}"]


@pytest.mark.parametrize(
    ("fields", "text"),
    [
        ({"testData": "red balls"}, "red balls"),
        ({"expectedResult": "It worked"}, "It worked"),
        ({}, '{"id": 1}'),
    ],
)
def test_failing_step_names_what_is_there(fields: dict[str, str], text: str) -> None:
    """A step without a description is named by its other fields."""
    case = {"name": "T", "steps": [{"id": 1, **fields}]}
    content = JsonToRobotConverter().convert_json_data({"testCases": [case]})

    assert f"    {UNCONVERTED}{text}\n" in content


@pytest.mark.parametrize(
    ("generator", "step", "data", "expected"),
    [
        (
            FileKeywordGenerator,
            "Verify the file does not exist",
            "a.txt",
            "File Should Not Exist    a.txt",
        ),
        (
            SSHKeywordGenerator,
            "Verify file does not exist",
            "path: /a",
            "File Should Not Exist    /a",
        ),
        (
            SSHKeywordGenerator,
            "Verify directory does not exist",
            "path: /a",
            "Directory Should Not Exist    /a",
        ),
        (
            BuiltInKeywordGenerator,
            "Verify it no longer contains the text",
            "list: a",
            "Should Not Contain    a    ${ITEM}",
        ),
        (WebKeywordGenerator, "Do not click it", "", None),
        (WebKeywordGenerator, "Juggle", "", None),
        (APIKeywordGenerator, "Check status is not 500", "", None),
        (APIKeywordGenerator, "Juggle", "", None),
        (DatabaseKeywordGenerator, "Verify row count is not 5", "", None),
        (DatabaseKeywordGenerator, "Juggle", "", None),
        (FileKeywordGenerator, "Juggle", "", None),
        (SSHKeywordGenerator, "Juggle", "", None),
        (BuiltInKeywordGenerator, "Juggle", "", None),
        (BuiltInKeywordGenerator, "Convert to number", "test_data_for_x", None),
    ],
)
def test_single_generators_follow_the_same_rules(
    generator: type[FileKeywordGenerator], step: str, data: str, expected: str | None
) -> None:
    """Each generator can also be used alone."""
    lines = generator().generate_step_keywords({"step": step, "testData": data})

    assert lines[-1].strip() == (expected or UNCONVERTED + step)


def test_deleting_a_file_can_include_the_check() -> None:
    """The step asks for both, and the check would be the opposite without this."""
    step = ("Delete the file and verify it no longer exists", "a.txt", "")

    assert _keywords(step) == ["Remove File    a.txt", "File Should Not Exist    a.txt"]
