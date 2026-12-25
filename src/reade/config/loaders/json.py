"""JSON configuration loader."""

import json
from typing import Any, ClassVar, Final

from reade.core.base.file_loader import FileLoaderBase
from reade.core.enums.file_type import FileType

# Every reason the standard parser gives in fixed words. Its pure-Python
# version quotes a character of the file in two others, so a reason that is
# not listed here is never repeated.
_KNOWN_REASONS: Final = frozenset(
    {
        "Expecting ',' delimiter",
        "Expecting ':' delimiter",
        "Expecting property name enclosed in double quotes",
        "Expecting value",
        "Extra data",
        "Illegal trailing comma before end of array",
        "Illegal trailing comma before end of object",
        "Invalid \\escape",
        "Invalid \\uXXXX escape",
        "Invalid control character at",
        "Unexpected UTF-8 BOM (decode using utf-8-sig)",
        "Unterminated string starting at",
    }
)
_NO_REASON: Final = "No reason given"
_NOT_GIVEN: Final = -1


class _CleanJsonError(json.JSONDecodeError):
    """Stands in for a parser error; it holds a reason and a line only.

    ``doc`` is empty, and ``colno`` and ``pos`` are -1, "not given": beside
    the reason, they would tell where in a value one character is.
    """

    def __init__(self, reason: str, line: int) -> None:
        """Create the error.

        Args:
            reason: What is wrong, in words that hold no file content.
            line: The line the parser reports, counted from 1.
        """
        # Not the parent's own __init__: it works the line out from the file
        # text, and writes the column and the character number.
        ValueError.__init__(self, f"{reason}: line {line}")
        self.msg = reason
        self.doc = ""
        self.pos = _NOT_GIVEN
        self.lineno = line
        self.colno = _NOT_GIVEN

    def __reduce__(self) -> tuple[type["_CleanJsonError"], tuple[str, int]]:
        """Rebuild from the reason and the line, when copied or pickled."""
        return type(self), (self.msg, self.lineno)


class JsonLoader(FileLoaderBase):
    """Loads JSON configuration files (``.json``).

    Format-specific parsing only; reading, suffix validation, and error
    mapping live in ``FileLoaderBase``. The parser's own error holds the
    whole file, so this loader replaces it before it is mapped.

    Stability: stable.
    """

    file_types: ClassVar[frozenset[FileType]] = frozenset({FileType.JSON})

    def _parse_content(self, content: str) -> dict[str, Any]:
        """Parse JSON content into a dictionary.

        Args:
            content: Raw JSON content.

        Returns:
            Parsed configuration as a dictionary.

        Raises:
            json.JSONDecodeError: If the content is not valid JSON. It
                replaces the parser's own error and gives the reason
                (``msg``) and the line (``lineno``), never file content:
                ``doc`` is empty, and ``colno`` and ``pos`` are -1, which
                means "not given".
            TypeError: If the document is not an object. Both are wrapped
                into ``ConfigError`` by ``FileLoaderBase.load``, as is any
                other error of the parser, which is not replaced.
        """
        # The parser's error holds the whole file, and raising inside the
        # except block would keep it as context. So raise only after it is
        # gone.
        data: Any = None
        failure: tuple[str, int] | None = None
        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            failure = (e.msg if e.msg in _KNOWN_REASONS else _NO_REASON, e.lineno)
        if failure is not None:
            raise _CleanJsonError(*failure)
        if not isinstance(data, dict):
            raise TypeError("JSON config must be an object, not an array or scalar")
        return data

    def _parse_failure_detail(self, error: Exception, /) -> str:
        """Return the reason and the failing line, for a replaced parser error."""
        if isinstance(error, _CleanJsonError):
            return f"not valid JSON: {error}"
        return ""
