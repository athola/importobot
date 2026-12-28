from __future__ import annotations

from typing import Any

from . import api as api
from . import config as config
from . import exceptions as exceptions
from .core.converter import JsonToRobotConverter as JsonToRobotConverter
from .exceptions import ConfigurationError as ConfigurationError
from .exceptions import ConversionError as ConversionError
from .exceptions import FileAccessError as FileAccessError
from .exceptions import FileNotFound as FileNotFound
from .exceptions import ImportobotError as ImportobotError
from .exceptions import ParseError as ParseError
from .exceptions import SecurityError as SecurityError
from .exceptions import SuggestionError as SuggestionError
from .exceptions import ValidationError as ValidationError

__version__: str
__all__: list[str]

def convert(payload: dict[str, Any] | str) -> str: ...
def convert_file(input_file: str, output_file: str) -> dict[str, Any]: ...
def convert_directory(input_dir: str, output_dir: str) -> dict[str, Any]: ...
