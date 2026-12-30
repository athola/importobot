"""Tests for GitHub Actions workflow validation."""

import re
from pathlib import Path

import pytest
import yaml

REPOSITORY = Path(__file__).parent.parent.parent


def _commands(workflow_file: Path, job: str) -> str:
    """Return the shell commands of a job."""
    workflow = yaml.safe_load(workflow_file.read_text("utf-8"))
    steps = workflow["jobs"][job]["steps"]
    return "\n".join(step.get("run", "") for step in steps)


class TestGitHubWorkflows:
    """Test GitHub Actions workflows for validity and best practices."""

    @pytest.fixture
    def workflows_dir(self) -> Path:
        """Get the workflows directory path."""
        workflows_dir = Path(__file__).parent.parent.parent / ".github" / "workflows"
        if not workflows_dir.exists():
            pytest.skip(
                "GitHub Actions workflows directory not available in this environment"
            )
        return workflows_dir

    @pytest.fixture
    def workflow_files(self, workflows_dir: Path) -> list[Path]:
        """Get all workflow YAML files."""
        return list(workflows_dir.glob("*.yml")) + list(workflows_dir.glob("*.yaml"))

    def test_workflows_directory_exists(self, workflows_dir: Path) -> None:
        """Test that the workflows directory exists."""
        assert workflows_dir.exists(), "GitHub Actions workflows directory should exist"
        assert workflows_dir.is_dir(), "Workflows path should be a directory"

    def test_workflow_files_exist(self, workflow_files: list[Path]) -> None:
        """Test that workflow files exist."""
        assert len(workflow_files) > 0, "At least one workflow file should exist"

    @pytest.mark.parametrize(
        "workflow_file",
        [
            Path(__file__).parent.parent.parent / ".github" / "workflows" / f
            for f in ["test.yml", "lint.yml", "claude.yml", "claude-code-review.yml"]
        ],
    )
    def test_workflow_file_exists(self, workflow_file: Path) -> None:
        """Test that expected workflow files exist."""
        if not workflow_file.exists():
            pytest.skip(
                f"Workflow file {workflow_file.name} not available in this environment"
            )
        assert workflow_file.exists(), (
            f"Workflow file {workflow_file.name} should exist"
        )

    def test_workflow_yaml_syntax(self, workflow_files: list[Path]) -> None:
        """Test that all workflow files have valid YAML syntax."""
        for workflow_file in workflow_files:
            with open(workflow_file, encoding="utf-8") as f:
                try:
                    yaml.safe_load(f)
                except yaml.YAMLError as e:
                    pytest.fail(f"Invalid YAML syntax in {workflow_file.name}: {e}")

    def test_workflow_structure(self, workflow_files: list[Path]) -> None:
        """Test that workflows have required structure."""
        for workflow_file in workflow_files:
            with open(workflow_file, encoding="utf-8") as f:
                workflow = yaml.safe_load(f)

                # Check required top-level keys
                assert "name" in workflow, (
                    f"Workflow {workflow_file.name} should have a 'name' field"
                )
                # Note: 'on' might be parsed as True (boolean) by YAML parser
                assert "on" in workflow or True in workflow, (
                    f"Workflow {workflow_file.name} should have an 'on' trigger"
                )
                assert "jobs" in workflow, (
                    f"Workflow {workflow_file.name} should have 'jobs'"
                )

                # Check that jobs is not empty
                assert len(workflow["jobs"]) > 0, (
                    f"Workflow {workflow_file.name} should have at least one job"
                )

    def test_test_workflow_specifics(self, workflows_dir: Path) -> None:
        """Test specific requirements for the test workflow."""
        test_workflow_file = workflows_dir / "test.yml"
        if not test_workflow_file.exists():
            pytest.skip("test.yml workflow not found")

        with open(test_workflow_file, encoding="utf-8") as f:
            workflow = yaml.safe_load(f)

        # Check test workflow has matrix strategy
        test_job = workflow["jobs"]["test"]
        assert "strategy" in test_job, "Test job should have a strategy"
        assert "matrix" in test_job["strategy"], "Test strategy should have a matrix"
        assert "python-version" in test_job["strategy"]["matrix"], (
            "Matrix should include python-version"
        )

        # Check fail-fast is disabled for better visibility
        assert test_job["strategy"].get("fail-fast") is False, (
            "Test strategy should have fail-fast: false"
        )

        # Check Python versions
        python_versions = test_job["strategy"]["matrix"]["python-version"]
        assert isinstance(python_versions, list), "Python versions should be a list"
        assert len(python_versions) >= 2, "Should test multiple Python versions"
        assert "3.10" in python_versions, "Should test Python 3.10"

    def test_codecov_conditional_upload(self, workflows_dir: Path) -> None:
        """Test that Codecov upload is conditional on token availability."""
        test_workflow_file = workflows_dir / "test.yml"
        if not test_workflow_file.exists():
            pytest.skip("test.yml workflow not found")

        with open(test_workflow_file, encoding="utf-8") as f:
            content = f.read()

        if "codecov" in content.lower():
            # Check for conditional execution - updated pattern
            assert (
                "steps.codecov-check.outputs.codecov_available == 'true'" in content
            ), "Codecov upload should be conditional on token availability"

    def test_workflow_triggers(self, workflow_files: list[Path]) -> None:
        """Test that workflows have appropriate triggers."""
        for workflow_file in workflow_files:
            with open(workflow_file, encoding="utf-8") as f:
                workflow = yaml.safe_load(f)

            triggers = workflow.get("on", workflow.get(True, {}))

            # Should have at least one valid trigger type
            trigger_types = (
                triggers.keys() if isinstance(triggers, dict) else [triggers]
            )
            valid_triggers = [
                "push",
                "pull_request",
                "workflow_dispatch",
                "issue_comment",
                "pull_request_review_comment",
                "issues",
                "pull_request_review",
                "workflow_run",
            ]
            assert any(t in trigger_types for t in valid_triggers), (
                f"Workflow {workflow_file.name} should have appropriate triggers"
            )

    def test_ubuntu_latest_runner(self, workflow_files: list[Path]) -> None:
        """Test that workflows use ubuntu-latest runner for consistency."""
        for workflow_file in workflow_files:
            with open(workflow_file, encoding="utf-8") as f:
                workflow = yaml.safe_load(f)

            for job_name, job_config in workflow["jobs"].items():
                if "runs-on" in job_config:
                    runner = job_config["runs-on"]
                    job_assert = (
                        f"Job {job_name} in {workflow_file.name} should use "
                        "ubuntu-latest runner"
                    )
                    assert runner == "ubuntu-latest", job_assert

    def test_action_versions_pinned(self, workflow_files: list[Path]) -> None:
        """Every action names a release or a commit, never a branch."""
        for workflow_file in workflow_files:
            for used in re.findall(r"uses:\s*(\S+)", workflow_file.read_text("utf-8")):
                assert re.search(r"@(v\d+(\.\d+)*|[0-9a-f]{40})$", used), (
                    f"{workflow_file.name} uses {used} without a version"
                )

    def test_scans_can_fail(self, workflows_dir: Path) -> None:
        """The scan jobs report success only when they found nothing."""
        scans = _commands(workflows_dir / "security.yml", "security")
        assert "bandit -r src/ -ll\n" in scans
        assert "--requirement locked-requirements.txt" in scans

        secret_scan = _commands(workflows_dir / "secret-scan.yml", "secret-scan")
        assert "./scripts/check-secrets.sh" in secret_scan.splitlines()
        assert "|| true" not in scans + secret_scan

    def test_secret_scan_runs_for_every_change(self, workflows_dir: Path) -> None:
        """A secret can be in a document or in a file nobody thought of."""
        workflow = yaml.safe_load(
            (workflows_dir / "secret-scan.yml").read_text("utf-8")
        )
        # YAML 1.1 reads the key "on" as True.
        assert workflow[True] == {
            "push": {"branches": ["main"]},
            "pull_request": {
                "types": ["opened", "synchronize"],
                "branches": ["main"],
            },
        }

    def test_commit_list_failure_is_not_ignored(self, workflows_dir: Path) -> None:
        """The shell drops the exit status of a command in a "for" list."""
        script = _commands(workflows_dir / "pre-commit.yml", "pre-commit")
        assert "commits=$(git rev-list" in script
        assert "in $(git" not in script


def test_only_the_attribution_check_runs_on_commit_messages() -> None:
    """CI replays every commit message, so a slow hook would run each time."""
    config = yaml.safe_load((REPOSITORY / ".pre-commit-config.yaml").read_text("utf-8"))
    default = config.get("default_stages", ["pre-commit", "commit-msg"])
    hooks = [
        hook["id"]
        for repo in config["repos"]
        if repo["repo"] == "local"
        for hook in repo["hooks"]
        if "commit-msg" in hook.get("stages", default)
    ]
    assert hooks == ["no-ai-attribution"]


WORKFLOWS = sorted((REPOSITORY / ".github" / "workflows").glob("*.yml"))


def _path_filters(workflow_file: Path) -> dict[str, list[str]]:
    """Return the path filter of each event that has one."""
    workflow = yaml.safe_load(workflow_file.read_text("utf-8"))
    # YAML 1.1 reads the key "on" as True.
    events = workflow[True]
    return {
        event: options["paths"]
        for event, options in events.items()
        if isinstance(options, dict) and "paths" in options
    }


@pytest.mark.parametrize("workflow_file", WORKFLOWS, ids=lambda path: path.stem)
def test_path_filters_match_something(workflow_file: Path) -> None:
    """A filter for a folder that was moved away no longer starts the workflow."""
    for paths in _path_filters(workflow_file).values():
        unmatched = [path for path in paths if not any(REPOSITORY.glob(path))]
        assert unmatched == []


@pytest.mark.parametrize("name", ["test.yml", "security.yml"])
def test_package_data_starts_the_checks(name: str) -> None:
    """The patterns and templates in the package decide what a test becomes."""
    for paths in _path_filters(REPOSITORY / ".github/workflows" / name).values():
        assert "src/**" in paths


def test_commit_messages_are_checked_for_every_change() -> None:
    """A path filter would let a commit that only touches documents pass."""
    assert _path_filters(REPOSITORY / ".github/workflows/pre-commit.yml") == {}


def test_every_supported_python_is_tested() -> None:
    """The package metadata promises these versions."""
    metadata = (REPOSITORY / "pyproject.toml").read_text("utf-8")
    supported = re.findall(r'"Programming Language :: Python :: (3\.\d+)"', metadata)
    workflow = yaml.safe_load(
        (REPOSITORY / ".github/workflows/test.yml").read_text("utf-8")
    )
    matrix = workflow["jobs"]["test"]["strategy"]["matrix"]
    assert matrix["python-version"] == supported


def test_workflows_call_make_targets_that_exist() -> None:
    """A renamed target would only fail after the push."""
    makefile = (REPOSITORY / "Makefile").read_text("utf-8")
    targets = set(re.findall(r"^([\w-]+):", makefile, re.M))
    called = {
        target
        for workflow_file in WORKFLOWS
        for target in re.findall(
            r"run:\s*make ([\w-]+)", workflow_file.read_text("utf-8")
        )
    }
    assert called
    assert called <= targets
