"""YAML configuration loader."""

from typing import Any, ClassVar, Final

import yaml
from yaml.reader import ReaderError

from reade.core.base.file_loader import FileLoaderBase
from reade.core.enums.file_type import FileType

_QUOTING_HINT: Final = "put a value with special characters in single quotes"


class _CleanYamlError(yaml.YAMLError):
    """Stands in for a parser error; its text holds no file content."""


class YamlLoader(FileLoaderBase):
    """Loads YAML configuration files (``.yaml`` / ``.yml``).

    Format-specific parsing only; reading, suffix validation, and error
    mapping live in ``FileLoaderBase``. The parser's own errors can quote
    the file, so this loader replaces them before they are mapped.

    Stability: stable.
    """

    file_types: ClassVar[frozenset[FileType]] = frozenset({FileType.YAML, FileType.YML})

    def _parse_content(self, content: str) -> dict[str, Any]:
        """Parse YAML content into a dictionary.

        Args:
            content: Raw YAML content.

        Returns:
            Parsed configuration as a dictionary; an empty document
            parses to an empty dictionary.

        Raises:
            yaml.YAMLError: If the content cannot be parsed. It replaces
                the parser's own error and holds line numbers, never file
                content.
            TypeError: If the document is not a mapping. Both are wrapped
                into ``ConfigError`` by ``FileLoaderBase.load``.
        """
        # The parser's error can hold the whole file, and raising inside the
        # except block would keep it as context. So raise only after it is
        # gone.
        data: Any = None
        failure = ""
        try:
            data = yaml.safe_load(content)
        except Exception as e:
            failure = _describe_failure(e, content)
        if failure:
            raise _CleanYamlError(failure)
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise TypeError("YAML config must be a mapping, not a sequence or scalar")
        return data

    def _parse_failure_detail(self, error: Exception, /) -> str:
        """Return the failing line and a hint, for a replaced parser error."""
        if isinstance(error, _CleanYamlError):
            return f"{error}; {_QUOTING_HINT}"
        return ""


def _describe_failure(error: Exception, content: str) -> str:
    """Say where the parser failed, in fixed words and line numbers only.

    Args:
        error: What the parser raised. Not always a ``yaml.YAMLError``: a
            value that does not fit its tag (``!!int x``) raises a plain
            ``ValueError``, for example.
        content: The parsed content, used only to count lines.

    Returns:
        Text that holds nothing from ``error`` or ``content`` but line
        numbers.
    """
    line: int | None = None
    start: int | None = None
    if isinstance(error, yaml.MarkedYAMLError):
        if error.problem_mark is not None:
            line = error.problem_mark.line + 1
        if error.context_mark is not None:
            start = error.context_mark.line + 1
    elif isinstance(error, ReaderError):
        line = content.count("\n", 0, error.position) + 1
    if line is None:
        return "not valid YAML (the parser gave no line)"
    if start is None or start == line:
        return f"not valid YAML at line {line}"
    return f"not valid YAML at line {line} (the broken part starts at line {start})"
