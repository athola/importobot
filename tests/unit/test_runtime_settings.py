"""Loggers, environment settings, contexts and imports behave as documented."""

import os
import subprocess
import sys
import types
from collections.abc import Iterator

import pytest

import importobot
from importobot.context import (
    ApplicationContext,
    clear_context,
    get_context,
    set_context,
)
from importobot.integrations.clients import (
    SupportedFormat,
    TestRailClient,
    get_api_client,
)


def _run(code: str, **env: str) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={**os.environ, **env},
        timeout=60,
        check=False,
    )


def test_each_module_gets_its_own_logger() -> None:
    """A logger carries the name of the module that asked for it."""
    names = []
    for name in ("first_module", "second_module"):
        module = types.ModuleType(name)
        exec(
            "from importobot.utils.logging import get_logger\nlog = get_logger()",
            module.__dict__,
        )
        names.append(module.__dict__["log"].name)
    assert names == ["first_module", "second_module"]


@pytest.mark.parametrize("package", ["core", "medallion", "services", "utils"])
def test_internal_packages_allow_importing_their_modules(package: str) -> None:
    """``from package import module`` works before anything loaded the module.

    Python asks the package for the name first and only looks for a module after
    an AttributeError, so this shows in a fresh interpreter alone.
    """
    result = _run(
        "import importlib, pkgutil, sys, importobot\n"
        f"package = importlib.import_module('importobot.{package}')\n"
        "names = [m.name for m in pkgutil.iter_modules(package.__path__)\n"
        "         if f'{package.__name__}.{m.name}' not in sys.modules]\n"
        "assert names, 'every module is loaded already'\n"
        "for name in names:\n"
        "    exec(f'from {package.__name__} import {name}')\n"
        "try:\n"
        "    package.NoSuchName\n"
        "except AttributeError as error:\n"
        "    print(error)\n"
    )
    assert result.returncode == 0, result.stderr
    assert f"'importobot.{package}' has no public attribute 'NoSuchName'" in (
        result.stdout
    )


def test_caching_package_is_deprecated() -> None:
    """Importing it warns once; importing importobot does not touch it."""
    result = _run(
        "import warnings\n"
        "warnings.simplefilter('error', DeprecationWarning)\n"
        "import importobot, importobot.context, importobot.cli.handlers\n"
        "with warnings.catch_warnings(record=True) as caught:\n"
        "    warnings.simplefilter('always')\n"
        "    from importobot.caching import LRUCache\n"
        "print([(w.category.__name__, str(w.message), w.filename) for w in caught])\n"
        "cache = LRUCache()\n"
        "cache.set('key', 'value')\n"
        "print(cache.get('key'))\n"
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "[('DeprecationWarning', 'importobot.caching is deprecated and will be "
        "removed in 0.2.0. Use functools.lru_cache or a caching library instead.', "
        "'<string>')]",
        "value",
    ]


def test_unusable_numbers_warn_and_use_the_default() -> None:
    """A typing error in a setting names the setting and does not stop the import."""
    names = [
        "IMPORTOBOT_MAX_JSON_SIZE_MB",
        "IMPORTOBOT_CONTEXT_MAX_SIZE",
        "IMPORTOBOT_CONTEXT_CLEANUP_INTERVAL",
        "IMPORTOBOT_STRING_CACHE_CLEAR_THRESHOLD",
        "IMPORTOBOT_SECURITY_RATE_LIMIT",
        "IMPORTOBOT_SECURITY_RATE_INTERVAL_SECONDS",
    ]
    result = _run(
        "import importobot, importobot.context\n"
        "from importobot.services.security_gateway import SecurityGateway\n"
        "SecurityGateway()\n"
        "print(importobot.config.MAX_JSON_SIZE_MB)",
        **dict.fromkeys(names, "4O"),
    )
    assert result.stdout.strip() == "10", result.stderr
    assert [name for name in names if name not in result.stderr] == []


def test_importing_the_package_loads_only_what_it_needs() -> None:
    """Robot Framework and the ingestion pipeline are loaded on first use."""
    result = _run(
        "import importobot, sys\n"
        "print({'robot', 'bleach', 'importobot.medallion.bronze.raw_data_processor'}"
        " & set(sys.modules))"
    )
    assert result.stdout.strip() == "set()", result.stderr


class TestContext:
    """A ``with`` block activates its context and restores the previous one."""

    @pytest.fixture(autouse=True)
    def _clean(self) -> Iterator[None]:
        clear_context()
        yield
        clear_context()

    def test_block_activates_and_restores(self) -> None:
        """Nested blocks return to the context around them."""
        ambient = ApplicationContext()
        set_context(ambient)
        with ApplicationContext() as outer:
            assert get_context() is outer
            with ApplicationContext() as inner:
                assert get_context() is inner
            assert get_context() is outer
        assert get_context() is ambient

    def test_restores_after_an_error(self) -> None:
        """An exception does not leave the inner context active."""
        ambient = ApplicationContext()
        set_context(ambient)
        with pytest.raises(ValueError, match="x"), ApplicationContext():
            raise ValueError("x")
        assert get_context() is ambient


def test_client_needs_only_the_address_and_tokens() -> None:
    """The documented short call works, with certificate checks on."""
    client = get_api_client(
        SupportedFormat.TESTRAIL, api_url="https://x.invalid", tokens=["t"]
    )
    assert isinstance(client, TestRailClient)
    assert client._session.verify is True


def test_exported_classes_work_as_types() -> None:
    """The hooks type-check this file, so a broken stub fails there."""

    class Special(importobot.ValidationError):
        """Subclass an exported exception."""

    converter: importobot.JsonToRobotConverter = importobot.JsonToRobotConverter()
    assert "T" in converter.convert({"name": "T", "steps": []})
    assert issubclass(Special, importobot.ImportobotError)
