"""Generated suites run as written: keywords exist and use the step's own data."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from robot.api import ExecutionResult
from robot.errors import DataError  # type: ignore[import-untyped]
from robot.libdocpkg import LibraryDocumentation  # type: ignore[import-untyped]
from robot.run import run  # type: ignore[import-untyped]
from robot.variables import Variables  # type: ignore[import-untyped]

from importobot import JsonToRobotConverter
from importobot.core.keywords.generators.database_keywords import (
    DatabaseKeywordGenerator,
)
from importobot.core.keywords.generators.operating_system_keywords import (
    OperatingSystemKeywordGenerator,
)
from importobot.core.keywords_registry import RobotFrameworkKeywordRegistry

Step = tuple[str, str, str]


def _convert(*steps: Step, **fields: Any) -> str:
    return JsonToRobotConverter().convert_json_data(
        {
            "testCases": [
                {
                    "name": "Example",
                    "steps": [
                        {"step": text, "testData": data, "expectedResult": expected}
                        for text, data, expected in steps
                    ],
                    **fields,
                }
            ]
        }
    )


def _keywords(*steps: Step) -> list[str]:
    """Return the keyword lines generated for the steps, without comments."""
    body = _convert(*steps).split("*** Test Cases ***", 1)[1]
    lines = (line.strip() for line in body.splitlines()[1:] if line.startswith(" "))
    return [line for line in lines if not line.startswith(("#", "["))]


def _normalized(keyword: str) -> str:
    return keyword.replace(" ", "").lower()


def _dry_run(content: str, folder: Path) -> str:
    """Return the message of Robot Framework's check of the suite, if it fails."""
    suite, output = folder / "suite.robot", folder / "output.xml"
    suite.write_text(content, encoding="utf-8")
    with (folder / "console.txt").open("w", encoding="utf-8") as console:
        run(
            str(suite),
            dryrun=True,
            output=str(output),
            log=None,
            report=None,
            stdout=console,
            stderr=console,
        )
    result = ExecutionResult(str(output))
    messages = [test.message for test in result.suite.all_tests if not test.passed]
    return "\n".join(messages + [error.message for error in result.errors])


# Every kind of step the generators handle, including ones that lack data.
CORPUS: list[Step] = [
    ("Run command", "command: echo hi", ""),
    ("Run command", "command: rm -rf /srv/build", ""),
    ("Run command", "command: touch a.txt b.txt", ""),
    ("Run command", "command: FOO=1 python app.py", ""),
    ("Run command", "command: psql -c 'select 1'", ""),
    ("Run curl", "command: curl -H 'Authorization: Bearer abc' http://x.io/?a=1", ""),
    ("List the folder", "command: ls", ""),
    ("Show the file", "command: cat notes.txt", ""),
    ("Read the value until done", "", ""),
    ("Connect to server", "host: h1, username: bob, password: pw", ""),
    ("Upload file", "source: /srv/a, destination: /srv/b", ""),
    ("Download file over ssh", "source: /srv/a, destination: /srv/b", ""),
    ("Verify file exists", "path: /etc/hosts", ""),
    ("Verify file exists", "report.txt", ""),
    ("Create directory", "directory: /srv/new", ""),
    ("List directory", "directory: /srv", ""),
    ("Delete the file", "confirm deletion of report.txt", ""),
    ("Copy the file", "from: a.txt, to: b.txt", ""),
    ("Transfer file", "", ""),
    ("Create file", "fileName: a.txt, fileContent: hello", ""),
    ("Create file", "", ""),
    ("Execute SQL query", "SELECT * FROM users WHERE id = 1", ""),
    ("Execute SQL query", "", ""),
    ("Connect to database", "database: mydb, user: u, password: p", ""),
    ("Connect to database", "", ""),
    ("Verify row count", "table: users", "3 rows"),
    ("Query and verify", "sql: SELECT 1, table: users", "returns 3 rows"),
    ("Send GET request", "url: /users", ""),
    ("Send PATCH request", "method: PATCH, url: /u/1, data: a=1", ""),
    ("Call the API", "endpoint: GET /users, session: main", "status 200"),
    ("Call the API", "method: POST, url: /users", "contains Bob"),
    ("Call the API", "tenant: a, region: b", ""),
    ("Create session", "alias: main, url: http://x.io", ""),
    ("Check response status", "", "201 Created"),
    ("Check response status", "", "Accepted"),
    ("Open browser", "example.com/login", ""),
    ("Navigate to URL", "/dashboard", ""),
    ("Enter username", "alice", ""),
    ("Enter password", "", ""),
    ("Enter credentials", "alice / s3cret", ""),
    ("Fill the form", "username: bob, password: p,w, city: X", ""),
    ("Click the Cancel button", "", ""),
    ("Click the logo", "", ""),
    ("Verify the welcome page", "username: bob", "Welcome back"),
    ("Verify the field", "element: id=name, text: Bob", ""),
    ("Verify the field", "element: id=name", ""),
    ("Verify output contains text", "container: abc, text: b", ""),
    ("Upload and verify", "name: a, size: 1", "successfully uploaded"),
    ("Check rapid deployment", "host: a, port: 1", ""),
    ("Compare checksum", "left: a, right: b", ""),
    ("Compare hash", "command_1: md5sum a, command_2: md5sum b", ""),
    ("Set variable", "name: ${x}, value: 5", ""),
    ("Set variable", "name: x, value: 5, scope: suite", ""),
    ("Get variable", "name: x", ""),
    ("Log message", "Deployment finished OK", ""),
    ("Log the result and verify it", "all good", "good"),
    ("Convert the value and verify it", "value: 5", "5"),
    ("Check the length", "item: abc", "3"),
    ("Count the items", "list: abc", "2"),
    ("Convert to integer", "value: 5", ""),
    ("Create a list", "items: a", ""),
    ("Evaluate the sum", "1 + 1", ""),
    ("Fail the test", "reason: broken", ""),
    ("Do something nobody has heard of", "", ""),
    ("Connect to the ssh server", "host: h1:2222, username: bob, password: pw", ""),
    ("Verify row count", "sql: SELECT 1", "at least 3 rows"),
    ("Query and verify", "table: users, sql: SELECT 1", "no rows"),
    ("Create list", "1, 2, 3", ""),
    ("Create dictionary", "a: 1, b: 2", ""),
    ("Send POST request", 'url: /u, body: {"a": 1, "b": [2]}, session: s1', ""),
    ("Click Save", "css=.a > .b", ""),
    ("Click login button", "", ""),
    ("Call the API", "url: /u, session: s1", "does not contain Bob"),
    ("Open browser", "", ""),
    ("Juggle three balls", "", ""),
]


@pytest.mark.parametrize("step", CORPUS, ids=lambda step: f"{step[0]}: {step[1]}")
def test_robot_framework_accepts_the_suite(step: Step, tmp_path: Path) -> None:
    """Each keyword exists, its library is imported and its arguments fit."""
    assert _dry_run(_convert(step), tmp_path) == ""


def test_local_and_remote_file_steps_share_a_suite(tmp_path: Path) -> None:
    """Keywords that two imported libraries have name the one that is meant."""
    content = _convert(
        ("Run command", "command: cat notes.txt", ""),
        ("Connect to server", "host: h1", ""),
        ("Download file over ssh", "source: /srv/a, destination: /srv/b", ""),
        ("Verify file exists", "report.txt", ""),
    )

    assert "    OperatingSystem.Get File    notes.txt" in content
    assert "    SSHLibrary.Get File    /srv/a    /srv/b" in content
    assert "    OperatingSystem.File Should Exist    report.txt" in content
    assert _dry_run(content, tmp_path) == ""


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (("Enter username", "alice", ""), "id=username    alice"),
        (("Enter username", "username: testuser", ""), "id=username    testuser"),
        (("Enter username", "", ""), "id=username    ${USERNAME}"),
        (("Enter password", "hunter2", ""), "id=password    hunter2"),
        (("Enter password", "password: a,b", ""), "id=password    a,b"),
        (
            ("Log message", "Deployment finished OK", ""),
            "Log    Deployment finished OK",
        ),
        (("Open browser", "example.com/login", ""), "    https://example.com/login   "),
        (("Navigate to URL", "http://x.io/a", ""), "http://x.io/a"),
        (("Click the Cancel button", "", ""), "Click Button    Cancel"),
        (("Click the logo", "", ""), "Click Element    ${LOCATOR}"),
        (
            ("Verify the welcome page", "username: bob", "Welcome back"),
            "Page Should Contain    Welcome back",
        ),
        (
            ("Verify the page", "https://example.com/x", ""),
            "Page Should Contain    https://example.com/x",
        ),
        (
            ("Verify the field", "element: id=name, text: Bob", ""),
            "SeleniumLibrary.Element Should Contain    id=name    Bob",
        ),
        (
            ("Verify the user", "admin with update rights", "Select an item"),
            "Page Should Contain    Select an item",
        ),
        (
            ("Execute SQL query", "SELECT * FROM users", ""),
            "Execute Sql String    SELECT * FROM users",
        ),
        (
            ("Execute SQL query", "sql: SELECT *\nFROM users", ""),
            "Execute Sql String    SELECT *\\nFROM users",
        ),
        (
            ("Execute SQL query", "query: SELECT resp_time FROM t", ""),
            "Execute Sql String    SELECT resp_time FROM t",
        ),
        (
            ("Connect to database", "database: mydb, user: u, password: p", ""),
            "Connect To Database    db_name=mydb    db_user=u    db_password=p",
        ),
        (
            ("Verify row count", "table: app.users", ""),
            "SELECT COUNT(*) FROM app.users",
        ),
        (("Send PATCH request", "method: PATCH, url: /u/1", ""), "PATCH On Session"),
        (("Send a POST request", "url: /u", ""), "POST On Session"),
        (("Check response status", "", "201 Created"), "Status Should Be    201"),
        (("Run command", "command: ls -la /srv", ""), "Run    ls -la /srv"),
        (("Run command", "command: rm -rf /srv/a", ""), "Run    rm -rf /srv/a"),
        (("Run command", "command: mkdir -p x", ""), "Run    mkdir -p x"),
        (("Run command", "command: cp -r src dst", ""), "Run    cp -r src dst"),
        (("Run command", "command: touch a.txt b.txt", ""), "Run    touch a.txt b.txt"),
        (
            (
                "Run curl",
                "command: curl -H 'Authorization: Bearer abc' http://x.io",
                "",
            ),
            "Run Process    curl    -H    Authorization: Bearer abc    http://x.io",
        ),
        (
            ("Delete the file", "confirm deletion of report.txt", ""),
            "Remove File    report.txt",
        ),
        (("Delete the file", "rm -f /srv/a.txt", ""), "Run    rm -f /srv/a.txt"),
        (("Delete the file", "out/report.txt", ""), "Remove File    out/report.txt"),
        (("Delete the file", "", ""), "Remove File    ${FILE_PATH}"),
        (("Create file", "", ""), "Create File    ${FILE_PATH}    ${FILE_CONTENT}"),
        (
            ("Copy the file", "from: a.txt, to: b.txt", ""),
            "Copy File    a.txt    b.txt",
        ),
        (("Set variable", "name: ${x}, value: 5", ""), "${x}=    Set Variable    5"),
        (("Log the result and verify it", "all good", "good"), "Log    all good"),
    ],
    ids=lambda value: value if isinstance(value, str) else f"{value[0]}: {value[1]}",
)
def test_steps_keep_their_own_values(step: Step, expected: str) -> None:
    """The data of a step is used, and data it lacks is an undefined variable."""
    assert expected in "\n".join(line + "   " for line in _keywords(step))


@pytest.mark.parametrize("command", ["psql -c 'x'", "logrotate -f A", "datefmt now"])
def test_commands_match_whole_names(command: str) -> None:
    """A command that starts like a known one is still a different command."""
    generator = OperatingSystemKeywordGenerator()

    assert generator.generate_command_keyword(command) == f"Run    {command}"


@pytest.mark.parametrize(
    "library", sorted(RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES)
)
def test_registry_lists_real_keywords(library: str) -> None:
    """The registry decides what is imported, so its names must exist."""
    try:
        documentation = LibraryDocumentation(
            "BuiltIn" if library == "builtin" else library
        )
    except DataError:
        pytest.skip(f"{library} is not installed")
    if not documentation.keywords:
        pytest.skip(f"{library} offers plain functions, not keywords (issue #82)")
    existing = {_normalized(keyword.name) for keyword in documentation.keywords}
    listed = RobotFrameworkKeywordRegistry.KEYWORD_LIBRARIES[library]

    assert [name for name in listed if _normalized(name) not in existing] == []


def test_credentials_use_the_given_values() -> None:
    """Both parts of a credential pair are entered."""
    assert _keywords(("Enter credentials", "alice / s3cret", "")) == [
        "SeleniumLibrary.Input Text    id=username    alice",
        "SeleniumLibrary.Input Password    id=password    s3cret",
    ]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            "postgresql://qa:s3cret@db.local:5432/orders",
            "db_module=psycopg2    db_name=orders    db_user=qa"
            "    db_password=s3cret    db_host=db.local    db_port=5432",
        ),
        (
            "Connection string: mysql://db.local/shop",
            "db_module=pymysql    db_name=shop    db_host=db.local",
        ),
        (
            "postgresql://qa:p%40ss%0A%24x@db.local/orders",
            "db_module=psycopg2    db_name=orders    db_user=qa"
            "    db_password=p@ss%0A%24x    db_host=db.local",
        ),
        ("sqlite:///users.db", "db_module=sqlite3    db_name=users.db"),
        (
            "db://localhost:5432/test",
            "db_name=test    db_host=localhost    db_port=5432",
        ),
    ],
)
def test_connection_urls_are_used(data: str, expected: str) -> None:
    """A connection URL holds the same values as separate labels."""
    keyword = DatabaseKeywordGenerator().generate_connect_keyword(data)

    assert keyword == f"Connect To Database    {expected}"


def test_form_values_stay_whole() -> None:
    """Commas and repeated spaces belong to the value they are in."""
    step = ("Fill the form", "username: a  b, password: p,w", "")

    assert _keywords(step) == [
        r"SeleniumLibrary.Input Text    id=username    a \ b",
        "SeleniumLibrary.Input Password    id=password    p,w",
    ]


@pytest.mark.parametrize(
    ("value", "keyword"), [("yes", "Select Checkbox"), ("no", "Unselect Checkbox")]
)
def test_checkboxes_get_the_given_state(value: str, keyword: str) -> None:
    """A checkbox in a form is cleared unless the data says otherwise."""
    step = ("Fill the form", f"username: a, password: b, remember: {value}", "")

    assert _keywords(step)[-1] == f"{keyword}    id=remember"


def test_values_that_start_with_a_hash_are_not_comments() -> None:
    """Robot Framework ignores the rest of a line after an unescaped hash."""
    assert _keywords(("Log message", "#42 is fixed", "")) == [r"Log    \#42 is fixed"]


def test_api_steps_check_the_response() -> None:
    """The request goes through a session and its body is what is compared."""
    step = ("Call the API", "method: PATCH, url: /u/1", "status 204, contains Bob")

    assert _keywords(step) == [
        "${response}=    PATCH On Session    default_session    /u/1",
        "Status Should Be    204",
        "Should Contain    ${response.text}    Bob",
    ]


def test_compared_commands_are_read_from_their_results() -> None:
    """Comparing two commands compares their output."""
    step = ("Compare hash", "command_1: md5sum a, command_2: md5sum b", "")

    assert _keywords(step) == [
        "${hash_source}=    Run Process    md5sum    a",
        "${hash_target}=    Run Process    md5sum    b",
        "Should Be Equal As Strings    ${hash_source.stdout}    ${hash_target.stdout}",
    ]


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (("Touch the Save button", "id=save", ""), "Fail    "),
        (("Click the Hash tab", "Hash", ""), "Click "),
        (("Select the cat category", "Pets", ""), "Fail    "),
        (
            ("Verify the cat picture is displayed", "cat.png", ""),
            "SeleniumLibrary.Page Should Contain    cat.png",
        ),
        (
            ("Verify the text", "cat is displayed", ""),
            "SeleniumLibrary.Page Should Contain    cat is displayed",
        ),
        (("Call chmod on the file", "a.txt", ""), "Fail    "),
        (("Enter username", "whoami", ""), "SeleniumLibrary.Input Text    id=username"),
        (("Enter password", "pwd", ""), "Input Password    id=password    pwd"),
        (("Click the button", "ls", ""), "Click Button    ls"),
        (("Echo the input", "abc", ""), "Fail    "),
        (("Initiate the download", "report", ""), "Fail    "),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else "",
)
def test_ordinary_words_are_not_run_as_commands(step: Step, expected: str) -> None:
    """Text from a test case is only run when it is a command."""
    (keyword,) = _keywords(step)
    assert keyword.startswith(expected)


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (("Look at it", "cat a.txt", ""), "Get File    a.txt"),
        (("Refresh the marker", "command: touch marker", ""), "Touch    marker"),
        (("Show the details", "stat -c %s a.txt", ""), "Run    stat -c %s a.txt"),
        (("Greet", "echo hello world", ""), "Run    echo hello world"),
        (("Show the user", "whoami", ""), "Run    whoami"),
        (("Sum it", "sha256sum a.txt", ""), "Run    sha256sum a.txt"),
        (("Execute remote command", "ls -la", ""), "Execute Command    ls -la"),
        (("Verify the file exists", "ls /srv/a", ""), "List Directory    /srv/a"),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else "",
)
def test_commands_in_the_data_are_run(step: Step, expected: str) -> None:
    """The data starts with a command, whatever the step calls it."""
    assert _keywords(step) == [expected]


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (("Click login button", "", ""), "Click Button    login"),
        (("Submit the form by clicking", "", ""), "Click Element    ${LOCATOR}"),
        (("Click the button", "id=btn-9", ""), "Click Element    id=btn-9"),
        (("Click Save", "css=.a > .b", ""), "Click Element    css=.a > .b"),
        (
            ("Click it", "locator: xpath=//a[@id='x' and text()='A b']", ""),
            "Click Element    xpath=//a[@id='x' and text()='A b']",
        ),
        (
            ("Click it", "xpath: //a[@id='x']", ""),
            "Click Element    xpath://a[@id='x']",
        ),
        (("Click it", "tab: main, id: go, x: 1", ""), "Click Element    id:go"),
        (("Click it", "//a[@id='x']", ""), "Click Element    //a[@id='x']"),
        (
            ("Enter username", "locator: id=user, value: bob", ""),
            "SeleniumLibrary.Input Text    id=user    bob",
        ),
        (
            ("Enter password", "locator: id=pw, value: secret", ""),
            "Input Password    id=pw    secret",
        ),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else "",
)
def test_elements_are_found_the_way_the_step_says(step: Step, expected: str) -> None:
    """Nothing is clicked or filled in that the step does not name."""
    assert _keywords(step) == [expected]


def test_browser_without_an_address_needs_one() -> None:
    """The address of a test server on this machine would be a wrong guess."""
    (keyword,) = _keywords(("Open browser", "", ""))
    assert keyword.startswith("Open Browser    ${URL}    chrome    options=")


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            "host: h1, port: 2222, username: bob, password: pw",
            ["Open Connection    h1    port=2222", "Login    bob    pw"],
        ),
        ("host: h1:2222", ["Open Connection    h1    port=2222"]),
        ("ssh -p 2222 bob.x@host-1", ["Open Connection    host-1    port=2222"]),
        (
            "ssh -i key.pem my-user@h1:22 password: pw",
            ["Open Connection    h1    port=22", "Login    my-user    pw"],
        ),
        ("host: fe80::1", ["Open Connection    fe80::1"]),
        (
            "host: ${HOST}, port: ${PORT}",
            ["Open Connection    ${HOST}    port=${PORT}"],
        ),
    ],
)
def test_ssh_connections_use_the_given_port(data: str, expected: list[str]) -> None:
    """Without it the connection goes to port 22, maybe on another machine."""
    assert _keywords(("Connect to the ssh server", data, "")) == expected


@pytest.mark.parametrize(
    ("step", "command"),
    [
        ("Move file on SSH server", "mv"),
        ("Copy file on SSH server", "cp"),
    ],
)
def test_a_file_moved_on_the_server_stays_there(step: str, command: str) -> None:
    """Put File would upload a file from the machine that runs the tests."""
    data = "source: /srv/old.txt destination: /srv/new.txt"

    assert _keywords((step, data, "")) == [
        f"Execute Command    {command} /srv/old.txt /srv/new.txt",
        "SSHLibrary.File Should Exist    /srv/new.txt",
    ]


@pytest.mark.parametrize(
    ("step", "keyword"),
    [
        ("Move file to SSH server", "Put File"),
        ("Copy file to the remote server", "Put File"),
        ("Copy file from the server", "SSHLibrary.Get File"),
    ],
)
def test_a_file_moved_between_machines_is_transferred(step: str, keyword: str) -> None:
    data = "source: /srv/a.txt destination: /srv/b.txt"

    assert _keywords((step, data, "")) == [f"{keyword}    /srv/a.txt    /srv/b.txt"]


@pytest.mark.parametrize(
    "step",
    [
        "Get file permissions on SSH server",
        "Get file size on SSH server",
        "Get the size of the file on the server",
    ],
)
def test_asking_about_a_file_does_not_download_it(step: str) -> None:
    """SSHLibrary has no keyword for this, so the author must write the step."""
    assert _keywords((step, "path: /srv/a.txt", "")) == [
        f"Fail    Step not converted: {step}"
    ]


@pytest.mark.parametrize(
    ("step", "keyword"),
    [
        ("Verify directory exists on SSH server", "SSHLibrary.Directory Should Exist"),
        ("Check that the folder exists", "Directory Should Exist"),
    ],
)
def test_a_directory_is_not_looked_for_on_a_page(step: str, keyword: str) -> None:
    assert _keywords((step, "path: /srv/data", "The directory exists")) == [
        f"{keyword}    /srv/data"
    ]


@pytest.mark.parametrize("path", ["/home/bob/a.txt", "/etc/a.conf", "/tmp/a.txt"])
def test_a_path_alone_does_not_make_a_file_remote(path: str) -> None:
    """These folders exist on the machine that runs the tests, too."""
    exists, absent = f"File Should Exist    {path}", f"File Should Not Exist    {path}"

    assert _keywords(("Verify file exists", path, "")) == [exists]
    assert _keywords(("Delete the file", path, "")) == [f"Remove File    {path}"]
    assert _keywords(("Verify the file does not exist", path, "")) == [absent]


def test_files_are_remote_in_a_test_that_uses_ssh() -> None:
    """The path of the step is used, and both kinds of step agree on the host."""
    path = "/home/bob/a.txt"
    connect = ("Connect via ssh", "host: h1", "")
    steps = ("Verify file exists", "Delete the file", "Create a file")

    assert _keywords(connect, *((step, path, "") for step in steps)) == [
        "Open Connection    h1",
        f"SSHLibrary.File Should Exist    {path}",
        f"Execute Command    rm -f {path}",
        f"SSHLibrary.File Should Not Exist    {path}",
        f"Execute Command    touch {path}",
        f"SSHLibrary.File Should Exist    {path}",
    ]


@pytest.mark.parametrize(
    ("expected", "condition"),
    [
        ("3 rows", "==    3"),
        ("returns 3 rows", "==    3"),
        ("Returns 1,000 records", "==    1000"),
        ("status 200 and 3 rows", "==    3"),
        ("at least 3 rows", ">=    3"),
        ("a minimum of 3 records", ">=    3"),
        ("no less than 3 rows", ">=    3"),
        ("3 or more rows", ">=    3"),
        ("at least one row", ">=    1"),
        ("at most 3 rows", "<=    3"),
        ("no more than 3 rows", "<=    3"),
        ("The count does not exceed 3", "<=    3"),
        ("more than 3 rows", ">    3"),
        ("fewer than 3 rows", "<    3"),
        ("does not return 3 rows", "!=    3"),
        ("no rows", "==    0"),
        ("does not return any rows", "==    0"),
        ("returns nothing", "==    0"),
        ("The user does not exist", "==    0"),
        ("one of the 3 rows", "==    3"),
        ("returns no matching records", "==    0"),
    ],
)
@pytest.mark.parametrize("step", ["Verify row count", "Query and verify"])
def test_row_counts_are_compared_as_stated(
    step: str, expected: str, condition: str
) -> None:
    """A limit is not the exact number, and no rows is a number, too."""
    assert _keywords((step, "table: users, sql: SELECT 1", expected)) == [
        f"Check Row Count    SELECT 1    {condition}"
    ]


@pytest.mark.parametrize(
    "step",
    [
        ("Verify row count", "sql: SELECT 1", "between 1 and 3 rows"),
        ("Query and verify", "table: users, sql: SELECT 1", "1 to 3 rows"),
        ("Query and verify", "table: users, sql: SELECT 1", "bob is not an admin"),
        ("Verify row count", "sql: SELECT 1", "never too many"),
        ("Verify the length", "abc", "at least 3"),
        ("Verify the count of items", "list: ${L}, item: a", "more than 3"),
    ],
    ids=lambda step: step[2],
)
def test_limits_without_a_keyword_fail(step: Step) -> None:
    """Checking for the exact number instead would test something else."""
    assert _keywords(step) == [f"Fail    Step not converted: {step[0]}"]


@pytest.mark.parametrize(
    ("data", "arguments"),
    [
        ("url: /u, body: a, session: s1", "s1    /u    data=a"),
        ("url: /u, body: a=1, headers: X", "default_session    /u    data=a=1"),
        (
            "url: /u, body: name: Bob, age: 3",
            "default_session    /u    data=name: Bob, age: 3",
        ),
        (
            'url: /u, body: {"a": [{"id": 1}, {"id": 2}], "b": "x}, y"}, session: s1',
            's1    /u    data={"a": [{"id": 1}, {"id": 2}], "b": "x}, y"}',
        ),
        ("url: /u, body: {a: 1, b: 2}, session: s1", "s1    /u    data={a: 1, b: 2}"),
        (
            'url: /u, body: {"a": "say \\"hi\\""}, session: s1',
            's1    /u    data={"a": "say \\\\"hi\\\\""}',
        ),
    ],
)
@pytest.mark.parametrize("step", ["Send POST request", "Call the API with POST"])
def test_request_bodies_end_where_the_next_field_starts(
    step: str, data: str, arguments: str
) -> None:
    """The body is sent whole, without the fields that follow it."""
    (keyword,) = _keywords((step, data, ""))
    assert keyword.removeprefix("${response}=    ") == f"POST On Session    {arguments}"


@pytest.mark.parametrize(
    ("expected", "check"),
    [
        ("contains Bob", "Should Contain    ${response.text}    Bob"),
        (
            "The body does not contain Bob",
            "Should Not Contain    ${response.text}    Bob",
        ),
        ("It no longer contains Bob", "Should Not Contain    ${response.text}    Bob"),
        ("Returns Not Found 404", "Status Should Be    404"),
        ("The status is not 500", "Fail    Step not converted: The status is not 500"),
        ("status code below 400", "Fail    Step not converted: status code below 400"),
    ],
)
def test_api_responses_are_checked_as_stated(expected: str, check: str) -> None:
    """A negation or a limit does not turn into the opposite."""
    assert _keywords(("Call the API", "url: /u, session: s1", expected)) == [
        "${response}=    GET On Session    s1    /u",
        check,
    ]


@pytest.mark.parametrize("expected", ["status is not 500", "status < 400"])
def test_status_checks_without_a_keyword_fail(expected: str) -> None:
    """Status Should Be only knows the exact status."""
    assert _keywords(("Check response status", "", expected)) == [
        "Fail    Step not converted: Check response status"
    ]


def test_failed_upload_is_not_checked_as_a_success() -> None:
    """The page would never show a text such as "not uploaded successfully"."""
    data = "file: a.txt, form: main"
    keywords = _keywords(("Upload and verify", data, "It is not uploaded successfully"))
    assert keywords[-1] == "Fail    Step not converted: It is not uploaded successfully"


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (("Create list", "1, 2, 3", ""), "Create List    1    2    3"),
        (("Create list", "items: a b, c", ""), "Create List    a b    c"),
        (("Create list", '["a, b", 2]', ""), "Create List    a, b    2"),
        (("Create list", "[a, b]", ""), "Create List    a    b"),
        (("Create list", "${ITEMS}", ""), "Create List    ${ITEMS}"),
        (
            ("Create dictionary", "a: 1, b: x=y", ""),
            "Create Dictionary    a=1    b=x=y",
        ),
        (("Create dictionary", "a=1, b=2", ""), "Create Dictionary    a=1    b=2"),
        (
            ("Create dictionary", "pairs: a=1, b=2", ""),
            "Create Dictionary    a=1    b=2",
        ),
        (
            ("Create dictionary", '{"a": "1, 2", "b": 2}', ""),
            "Create Dictionary    a=1, 2    b=2",
        ),
    ],
    ids=str,
)
def test_collections_get_one_argument_per_item(step: Step, expected: str) -> None:
    """One argument with commas in it would be a single item."""
    assert _keywords(step) == [expected]


def test_an_equals_sign_does_not_make_an_argument_a_setting() -> None:
    """Run Process would read shell=1 as an option of its own."""
    steps: list[Step] = [
        ("Compare hash", "command_1: dd if=a, command_2: dd if=b", ""),
        ("Run curl", "command: curl -d shell=1 http://x.io", ""),
        ("Run curl", "command: curl x.io/?a=1 && ls", ""),
    ]

    assert _keywords(*steps) == [
        r"${hash_source}=    Run Process    dd    if\=a",
        r"${hash_target}=    Run Process    dd    if\=b",
        "Should Be Equal As Strings    ${hash_source.stdout}    ${hash_target.stdout}",
        r"Run Process    curl    -d    shell\=1    http://x.io",
        r"Run Process    curl x.io/?a\=1 && ls    shell=True",
    ]


@pytest.mark.parametrize(
    ("steps", "resolved"),
    [
        (("Log message", r"C:\temp\new.txt", ""), [r"C:\temp\new.txt"]),
        (("Verify file exists", r"path: C:\temp\new.txt", ""), [r"C:\temp\new.txt"]),
        (("Delete the file", r"path: \\nas\new\a.txt", ""), [r"\\nas\new\a.txt"]),
        (
            ("Run command", r"command: grep '\bnew\b' C:\temp\x=1", ""),
            [r"grep '\bnew\b' C:\temp\x=1"],
        ),
        (
            ("Run curl", r"command: curl -d 'a\nb=c' http://x.io", ""),
            ["curl", "-d", r"a\nb=c", "http://x.io"],
        ),
        (
            ("Fill the form", r'{"username": "dom\\new", "password": "p"}', ""),
            ["id=username", r"dom\new"],
        ),
        (
            ("Create file on remote server", r"file: /a content: C:\new", ""),
            [r"printf '%s' 'C:\new' > /a"],
        ),
    ],
    ids=lambda value: value[0] if isinstance(value, tuple) else "",
)
def test_backslashes_reach_the_keyword(steps: Step, resolved: list[str]) -> None:
    """A backslash in imported text is a character, not a Robot Framework escape."""
    cells = re.split(r" {2,}", _keywords(steps)[0])

    assert [Variables().replace_scalar(cell) for cell in cells[1:]] == resolved


def test_backslashes_in_names_and_documentation_are_kept(tmp_path: Path) -> None:
    """Test names and documentation resolve escapes as well."""
    content = _convert(
        ("Log message", "hi", ""), name=r"Read C:\new", description=r"\d+"
    )
    suite = tmp_path / "suite.robot"
    suite.write_text(content, encoding="utf-8")
    output = tmp_path / "output.xml"
    with (tmp_path / "console.txt").open("w", encoding="utf-8") as console:
        run(str(suite), output=str(output), log=None, report=None, stdout=console)
    test = ExecutionResult(str(output)).suite.tests[0]

    assert (test.name, test.doc) == (r"Read C:\new", r"\d+")


def test_tags_and_documentation_keep_their_text(tmp_path: Path) -> None:
    """A leading hash or two spaces are part of a tag, not Robot Framework syntax."""
    content = _convert(
        ("Log message", "hi", ""), labels=["#smoke", "two  words"], description="#42 x"
    )

    tags = next(line for line in content.splitlines() if "[Tags]" in line)
    assert re.split(r" {4}", tags) == ["", "[Tags]", r"\#smoke", r"two \ words"]
    assert r"Documentation    \#42 x" in content
    assert _dry_run(content, tmp_path) == ""


def test_browser_keeps_its_security_checks() -> None:
    """Generated suites test the site under the rules real visitors get."""
    content = _convert(("Open browser", "https://example.com", ""))

    assert "--headless" in content
    assert "web-security" not in content
    assert "insecure-content" not in content
