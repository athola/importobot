"""The wording of a step decides its keyword; words inside values do not.

Each test converts a whole test case, because the keyword a step gets depends on
the intent matcher as well as on the generator.
"""

from __future__ import annotations

import pytest

from importobot import JsonToRobotConverter


def convert_step(description: str, test_data: str = "") -> list[str]:
    """Return the keyword lines that one step converts to, without comments."""
    robot = JsonToRobotConverter().convert_json_data(
        {
            "testCase": {
                "name": "Wording",
                "steps": [{"step": description, "testData": test_data}],
            }
        }
    )
    body = robot.split("*** Test Cases ***", 1)[1].split("Wording", 1)[1]
    lines = (line.strip() for line in body.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


class TestSshCommands:
    """Start Command does not wait for the command, so it must be asked for."""

    @pytest.mark.parametrize(
        ("description", "command"),
        [
            ("SSH execute command", "systemctl restart nginx"),
            ("Execute the ssh command", "systemctl start nginx"),
            ("Execute the ssh command", "grep start process.log"),
            ("Execute the ssh restart command", "/opt/app/restart.sh"),
            ("Run the start command via SSH: execute command", "/opt/start.sh"),
            ("Execute the ssh command", "cat readme > output.txt"),
            ("Execute ssh command and read the output", "cat /var/log/x"),
        ],
    )
    def test_a_command_to_execute_is_waited_for(
        self, description: str, command: str
    ) -> None:
        """An executed command is waited for, whatever words it contains.

        GIVEN a step that executes a command over SSH
        WHEN the command or the description holds "start" or "read"
        THEN the step waits for the command that it names
        """
        assert convert_step(description, f"command: {command}") == [
            f"Execute Command    {command}"
        ]

    @pytest.mark.parametrize(
        "description",
        ["SSH start command in background", "Start the process with an ssh command"],
    )
    def test_a_started_command_runs_in_the_background(self, description: str) -> None:
        """A step that starts a command does not wait for it.

        GIVEN a step that starts a command over SSH
        WHEN it is converted
        THEN it uses Start Command with the given command
        """
        assert convert_step(description, "command: sleep 9") == [
            "Start Command    sleep 9"
        ]


class TestSshLogin:
    """The password is used unless the step logs in with a key."""

    @pytest.mark.parametrize(
        ("description", "username", "password"),
        [
            ("SSH login via keyboard", "bob", "x"),
            ("SSH login to monkey host", "bob", "x"),
            ("SSH login to the private server", "bob", "x"),
            ("SSH login", "bob", "monkey1"),
            ("SSH login", "keymaster", "x"),
        ],
    )
    def test_a_password_login_uses_the_password(
        self, description: str, username: str, password: str
    ) -> None:
        """A given password is not dropped for a key nobody mentioned.

        GIVEN a login step with a user name and a password
        WHEN "key" is only a part of another word
        THEN the step logs in with that password
        """
        data = f"username: {username}, password: {password}"

        assert convert_step(description, data) == [f"Login    {username}    {password}"]

    @pytest.mark.parametrize(
        ("description", "data", "expected"),
        [
            ("SSH login with public key", "username: bob, keyfile: /k", "bob    /k"),
            ("SSH login", "username: bob, keyfile: /k", "bob    /k"),
            ("SSH login", "username: bob, key: /k", "bob    /k"),
            ("SSH login with a key", "username: bob", "bob    ${keyfile}"),
            ("SSH login with a key", "", "${username}    ${keyfile}"),
        ],
    )
    def test_a_key_login_uses_the_key(
        self, description: str, data: str, expected: str
    ) -> None:
        """A key in the wording or in a label means a login with a key.

        GIVEN a login step that names a key
        WHEN it is converted
        THEN it uses Login With Public Key, with variables for missing values
        """
        assert convert_step(description, data) == [
            f"Login With Public Key    {expected}"
        ]


class TestSshDisconnect:
    """Closing every connection ends sessions that later steps still need."""

    @pytest.mark.parametrize(
        ("description", "data"),
        [
            ("Close SSH connection to the firewall", ""),
            ("Close SSH connection", "host: all.example"),
            ("Close the ssh connection after all checks", ""),
        ],
    )
    def test_one_connection_is_closed(self, description: str, data: str) -> None:
        """Only the current connection is closed unless the step says all.

        GIVEN a step that closes one connection
        WHEN "all" appears for another reason
        THEN the other connections stay open
        """
        assert convert_step(description, data) == ["Close Connection"]

    @pytest.mark.parametrize(
        "description", ["Close all SSH connections", "Close all of the ssh connections"]
    )
    def test_all_connections_are_closed(self, description: str) -> None:
        """A step that closes all connections closes them all.

        GIVEN a step that closes all SSH connections
        WHEN it is converted
        THEN it uses Close All Connections
        """
        assert convert_step(description) == ["Close All Connections"]


class TestTransferDirection:
    """A transfer in the wrong direction overwrites the file it should fetch."""

    PATHS = "Remote File Path: /r, Local Destination Path: /l"

    @pytest.mark.parametrize(
        ("description", "data"),
        [
            ("Transfer file via ssh", PATHS),
            ("Transfer file from the server", "source: /r, destination: /l"),
            ("Transfer file from remote host", "source: /r, destination: /l"),
            ("Download file from server", PATHS),
        ],
    )
    def test_a_remote_source_is_downloaded(self, description: str, data: str) -> None:
        """A file that is on the server is fetched from it.

        GIVEN a transfer whose source is the remote machine
        WHEN it is converted
        THEN it uses the Get File keyword of SSHLibrary
        """
        assert convert_step(description, data) == ["SSHLibrary.Get File    /r    /l"]

    @pytest.mark.parametrize(
        "description",
        [
            "Transfer file to the target server",
            "Transfer file from local to the remote server",
            "Upload file to the server",
            "Transfer file via ssh",
        ],
    )
    def test_a_local_source_is_uploaded(self, description: str) -> None:
        """A file that goes to the server is put there.

        GIVEN a transfer to the remote machine
        WHEN "get" is only a part of "target", or no direction is named
        THEN it uses Put File
        """
        assert convert_step(description, "source: /l, destination: /r") == [
            "Put File    /l    /r"
        ]

    def test_a_local_transfer_reaches_its_destination(self) -> None:
        """A transfer between two local paths creates the destination.

        GIVEN a transfer with a source and a destination and no remote machine
        WHEN it is converted
        THEN the file is copied, not only read
        """
        assert convert_step("Transfer file", "source: /a, destination: /b") == [
            "Copy File    /a    /b"
        ]


class TestFileCreation:
    """The variable that holds the content is never the path."""

    @pytest.mark.parametrize(
        ("description", "data", "expected"),
        [
            ("Create file ${name} with ${content}", "", "${name}    ${content}"),
            ("Create file ${f} with ${file_content}", "", "${f}    ${file_content}"),
            ("Write ${file_content} to file ${f}", "", "${f}    ${file_content}"),
            ("Create file ${f}", "", "${f}    ${FILE_CONTENT}"),
            ("Create file with ${content}", "/a/b.txt", "/a/b.txt    ${content}"),
            ("Create file with ${content}", "", "${FILE_PATH}    ${content}"),
        ],
    )
    def test_path_and_content_are_told_apart(
        self, description: str, data: str, expected: str
    ) -> None:
        """Path and content keep their places in any word order.

        GIVEN a step that creates a file from variables
        WHEN the content is named before or after the path
        THEN Create File gets the path first and the content second
        """
        assert convert_step(description, data) == [f"Create File    {expected}"]


class TestSshConfiguration:
    """Both configuration keywords of SSHLibrary can be reached."""

    @pytest.mark.parametrize(
        ("description", "keyword"),
        [
            ("Set default SSH configuration", "Set Default Configuration"),
            ("Set default configuration for ssh", "Set Default Configuration"),
            ("Set SSH client configuration", "Set Client Configuration"),
        ],
    )
    def test_the_named_configuration_is_set(
        self, description: str, keyword: str
    ) -> None:
        """Default options apply to later connections, client options to this one.

        GIVEN a step that sets the default or the client configuration
        WHEN it is converted
        THEN it uses that keyword and passes the option by name
        """
        assert convert_step(description, "timeout: 5") == [f"{keyword}    timeout=5"]
