"""Unit tests for blueprint registry helpers."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest

from importobot.core.templates.blueprints import registry
from importobot.core.templates.blueprints.storage import TemplateIngestionError

TEMPLATE = """*** Test Cases ***
Sample
    Switch Connection    Box
    Execute Command    uptime
    Log    Hello
"""


@pytest.fixture(autouse=True)
def _restrict_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


@pytest.fixture(autouse=True)
def reset_registry_state() -> Iterator[None]:
    registry.TEMPLATE_REGISTRY.clear()
    registry.KNOWLEDGE_BASE.clear()
    registry.RESOURCE_IMPORTS.clear()
    registry.TEMPLATE_STATE["base_dir"] = None
    yield
    registry.TEMPLATE_REGISTRY.clear()
    registry.KNOWLEDGE_BASE.clear()
    registry.RESOURCE_IMPORTS.clear()
    registry.TEMPLATE_STATE["base_dir"] = None


def test_derive_template_keys_generates_variants() -> None:
    keys = registry.template_name_candidates("My Template")
    assert "My Template" in keys
    assert "my template" in keys
    assert "my_template" in keys
    assert "mytemplate" in keys


def test_configure_template_sources_registers_template(tmp_path: Path) -> None:
    template_file = tmp_path / "example.robot"
    template_file.write_text(
        "*** Test Cases ***\nSample\n    Log    Hello\n", encoding="utf-8"
    )

    registry.configure_template_sources([str(template_file)])

    template = registry.get_template("example")
    assert template is not None
    assert "Sample" in template.template


def test_configure_template_sources_learns_patterns(tmp_path: Path) -> None:
    content = """*** Test Cases ***
Sample
    Switch Connection    Controller
    Write    setconfig --proc_name foo
    ${result}=    Read Until Regexp    setconfig task completed
"""
    template_file = tmp_path / "setconfig.robot"
    template_file.write_text(content, encoding="utf-8")

    registry.configure_template_sources([str(template_file)])

    # Find by library+keyword
    pattern = registry.find_step_pattern(
        library="SSHLibrary", keyword="Write", command_token="setconfig"
    )
    assert pattern is not None
    assert pattern.library == "SSHLibrary"
    assert pattern.keyword == "Write"
    assert pattern.command_token == "setconfig"
    assert any("Read Until Regexp" in line for line in pattern.lines)

    # Can also find by command token alone
    pattern_by_token = registry.find_step_pattern(command_token="setconfig")
    assert pattern_by_token is not None
    assert pattern_by_token.command_token == "setconfig"


def test_configure_template_sources_skips_python_helpers(tmp_path: Path) -> None:
    bad_py = tmp_path / "broken.py"
    bad_py.write_text("def oops(:\n", encoding="utf-8")

    registry.configure_template_sources([str(bad_py)])

    assert len(registry.TEMPLATE_REGISTRY._templates) == 0


def test_configure_template_sources_rejects_large_files(tmp_path: Path) -> None:
    large_robot = tmp_path / "huge.robot"
    large_robot.write_text("*" * (2 * 1024 * 1024 + 10), encoding="utf-8")

    with pytest.raises(TemplateIngestionError, match="exceeds size limit"):
        registry.configure_template_sources([str(large_robot)])

    assert len(registry.TEMPLATE_REGISTRY._templates) == 0


@pytest.mark.skipif(
    not hasattr(os, "symlink") or os.name == "nt", reason="Symlinks unavailable"
)
def test_configure_template_sources_rejects_symlink(tmp_path: Path) -> None:
    target = tmp_path / "source.robot"
    target.write_text("*** Test Cases ***\nCase\n    Log    Ok\n", encoding="utf-8")
    link = tmp_path / "link.robot"
    os.symlink(target, link)

    with pytest.raises(TemplateIngestionError, match="symlink"):
        registry.configure_template_sources([str(link)])

    assert registry.get_template("link") is None


def test_configure_template_sources_rejects_binary_file(tmp_path: Path) -> None:
    binary_file = tmp_path / "binary.robot"
    binary_file.write_bytes(b"\x00\x01\x02non-text")

    with pytest.raises(TemplateIngestionError, match="binary data"):
        registry.configure_template_sources([str(binary_file)])

    assert registry.get_template("binary") is None


def test_configure_template_sources_rejects_outside_cwd(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.robot"
    content = "*** Test Cases ***\nCase\n    Log    Outside\n"
    outside.write_text(content, encoding="utf-8")

    with pytest.raises(TemplateIngestionError, match="EXTERNAL_TEMPLATES=1"):
        registry.configure_template_sources([str(outside)])

    assert registry.get_template("outside") is None


def test_configure_template_sources_rejects_parent_directory_reference(
    tmp_path: Path,
) -> None:
    """Explicit '..' path entries are refused when they leave the folder."""
    escape_target = tmp_path.parent / "escape.robot"
    escape_target.write_text(
        "*** Test Cases ***\nCase\n    Log    Escaped\n", encoding="utf-8"
    )

    with pytest.raises(TemplateIngestionError, match="EXTERNAL_TEMPLATES=1"):
        registry.configure_template_sources([str(Path("..") / "escape.robot")])

    assert registry.get_template("escape") is None


def test_configure_template_sources_rejects_unreadable_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    template_file = tmp_path / "unreadable.robot"
    template_file.write_text(TEMPLATE, encoding="utf-8")
    monkeypatch.setattr(Path, "read_text", Mock(side_effect=OSError("denied")))

    with pytest.raises(TemplateIngestionError, match=r"unreadable\.robot: denied"):
        registry.configure_template_sources([str(template_file)])

    assert registry.get_template("unreadable") is None


@pytest.mark.parametrize("name", ["latin.robot", "latin.resource"])
def test_a_file_in_another_encoding_is_named(tmp_path: Path, name: str) -> None:
    """The error used to say only which byte was wrong."""
    (tmp_path / name).write_bytes(TEMPLATE.encode() + "# é".encode("latin-1"))

    with pytest.raises(TemplateIngestionError, match=f"{name} is not UTF-8 text"):
        registry.configure_template_sources([name])


def test_unusable_files_in_a_folder_are_skipped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Only the folder was asked for, so its other files need not be templates."""
    folder = tmp_path / "templates"
    folder.mkdir()
    (folder / "a.robot").write_bytes(b"\xe9 text")
    (folder / "b.md").write_text("# Notes", encoding="utf-8")
    (folder / "c.robot").symlink_to(tmp_path / "good.robot")
    (folder / "unsafe.robot").write_text(
        TEMPLATE.replace("Hello", "${{1}}"), encoding="utf-8"
    )
    (tmp_path / "good.robot").write_text(TEMPLATE, encoding="utf-8")

    with pytest.raises(TemplateIngestionError, match="no usable template"):
        registry.configure_template_sources(["templates"])
    assert registry.find_step_pattern(command_token="uptime") is None
    assert [
        r.args[0] for r in caplog.records if isinstance(r.args, tuple) and r.args
    ] == [folder / name for name in ("a.robot", "b.md", "c.robot", "unsafe.robot")]

    (folder / "z.robot").write_text(TEMPLATE, encoding="utf-8")
    registry.configure_template_sources(["templates"])
    assert registry.get_template("z") is not None


def test_a_read_only_working_directory_only_costs_the_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cache makes the next run faster; this one can do without it."""
    (tmp_path / "t.robot").write_text(TEMPLATE, encoding="utf-8")
    monkeypatch.setenv("IMPORTOBOT_BLUEPRINT_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(Path, "mkdir", Mock(side_effect=PermissionError("read-only")))

    registry.configure_template_sources(["t.robot"])

    assert registry.get_template("t") is not None


@pytest.mark.parametrize("content", [b"[]", b"\xff", b"{"])
def test_a_damaged_cache_is_not_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes
) -> None:
    """The template is read again instead."""
    cache = tmp_path / "cache"
    monkeypatch.setenv("IMPORTOBOT_BLUEPRINT_CACHE_DIR", str(cache))
    (tmp_path / "t.robot").write_text(TEMPLATE, encoding="utf-8")
    registry.configure_template_sources(["t.robot"])
    (entry,) = cache.iterdir()
    stored = entry.read_bytes()
    entry.write_bytes(content)

    registry.configure_template_sources(["t.robot"])

    assert registry.get_template("t") is not None
    assert entry.read_bytes() == stored


@pytest.mark.parametrize("value", ["0", "false", "no", "off"])
def test_the_cache_can_be_switched_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Only "0" used to work."""
    monkeypatch.setenv("IMPORTOBOT_BLUEPRINT_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("IMPORTOBOT_BLUEPRINT_CACHE", value)
    (tmp_path / "t.robot").write_text(TEMPLATE, encoding="utf-8")

    registry.configure_template_sources(["t.robot"])

    assert not (tmp_path / "cache").exists()


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_outside_templates_can_be_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    (tmp_path / "t.robot").write_text(TEMPLATE, encoding="utf-8")
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.setenv("IMPORTOBOT_ALLOW_EXTERNAL_TEMPLATES", value)

    registry.configure_template_sources(["../t.robot"])

    assert registry.get_template("t") is not None


@pytest.mark.parametrize(
    ("line", "keyword", "library"),
    [
        ("Write    ls -l", "Write", "SSHLibrary"),
        ("Execute Command    ls -l", "Execute Command", "SSHLibrary"),
        ("Run And Return Stdout    ls -l", "Run And Return Stdout", "OperatingSystem"),
        ("Run Process    ls -l", "Run Process", "Process"),
        ("Start Process    ls -l", "Start Process", "Process"),
        ("Run    ls -l", "Run", "OperatingSystem"),
    ],
)
def test_each_command_keyword_is_learned(
    tmp_path: Path, line: str, keyword: str, library: str
) -> None:
    """The keyword and its library decide which steps the pattern fits."""
    text = f"*** Test Cases ***\nA\n    Switch Connection    Box\n    {line}\n"
    (tmp_path / "t.robot").write_text(text, encoding="utf-8")

    registry.configure_template_sources(["t.robot"])

    pattern = registry.find_step_pattern(command_token="ls")
    assert pattern is not None
    assert (pattern.keyword, pattern.library) == (
        keyword,
        library,
    )
    assert pattern.lines[1] == f"    {keyword}    {{{{COMMAND_LINE}}}}"


def test_configure_template_sources_rejects_inline_python(tmp_path: Path) -> None:
    template_file = tmp_path / "unsafe.robot"
    template_file.write_text(
        "*** Test Cases ***\nCase\n    Log    ${{1+1}}\n", encoding="utf-8"
    )

    with pytest.raises(TemplateIngestionError, match="disallowed constructs"):
        registry.configure_template_sources([str(template_file)])

    assert registry.get_template("unsafe") is None


def test_configure_template_sources_rejects_private_placeholder(tmp_path: Path) -> None:
    template_file = tmp_path / "private.robot"
    template_file.write_text(
        "*** Test Cases ***\nCase\n    Log    $__secret\n", encoding="utf-8"
    )

    with pytest.raises(TemplateIngestionError, match="__secret"):
        registry.configure_template_sources([str(template_file)])

    assert registry.get_template("private") is None


def test_resource_with_evaluate_is_rejected(tmp_path: Path) -> None:
    resource = tmp_path / "helper.resource"
    resource.write_text(
        "*** Keywords ***\nEvaluate Helper\n    Evaluate    1+1\n", encoding="utf-8"
    )

    with pytest.raises(TemplateIngestionError, match="disallowed constructs"):
        registry.configure_template_sources([str(resource)])

    assert registry.RESOURCE_IMPORTS == []


def test_sandboxed_template_render_safe_truncates_and_sanitises() -> None:
    template = registry.SandboxedTemplate("Value: $name")
    long_value = "a" * (registry.MAX_TEMPLATE_VALUE_LENGTH + 10)
    rendered = template.render_safe({"name": long_value + "\x00\x07"})
    assert rendered.startswith("Value: ")
    payload = rendered.split("Value: ", 1)[1]
    assert len(payload) == registry.MAX_TEMPLATE_VALUE_LENGTH
    assert "\x00" not in payload
    assert "\x07" not in payload
