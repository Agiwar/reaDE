"""Base file loader implementing the shared loading template."""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, ClassVar

from reade.core.enums.file_type import FileType
from reade.core.errors.base import ReadeError
from reade.core.errors.config import ConfigError


class FileLoaderBase(ABC):
    """Template-method base for configuration file loaders.

    Implements the shared loading pipeline — suffix guard, file read,
    error mapping — so subclasses only provide format-specific parsing
    via ``_parse_content``. Satisfies the ``ConfigLoader`` protocol.

    Attributes:
        file_types: The file types this loader handles. Subclasses must
            declare it. The suffix guard in ``load`` validates against
            this loader's own types only — never against all known
            types — so a loader can never silently parse a format it
            does not own. Factories derive their type-to-loader mapping
            from the same declaration.

    Stability: stable.
    """

    file_types: ClassVar[frozenset[FileType]]

    def load(self, path: Path, /) -> dict[str, Any]:
        """Load a configuration file and return its parsed content.

        Args:
            path: Path to the configuration file.

        Returns:
            Parsed configuration as a dictionary.

        Raises:
            OSError: If the file cannot be read (including
                ``FileNotFoundError``); passed through unchanged.
            ConfigError: If this loader does not handle the file's
                format, or the content cannot be parsed. For parse
                failures the original parser exception is attached as
                the cause (``raise ... from``). A loader whose parser
                can quote the file in its errors may attach a clean
                replacement instead, which holds no file content.
        """
        suffix = path.suffix.lower()
        if suffix not in {file_type.value for file_type in self.file_types}:
            raise ConfigError(f"{type(self).__name__} does not handle {suffix!r}")

        content = path.read_text(encoding="utf-8")
        try:
            return self._parse_content(content)
        except ReadeError:
            raise
        except Exception as e:
            message = f"Failed to parse {path}"
            detail = self._parse_failure_detail(e)
            if detail:
                message = f"{message}: {detail}"
            raise ConfigError(message) from e

    @abstractmethod
    def _parse_content(self, content: str) -> dict[str, Any]:
        """Parse raw file content into a dictionary.

        Implementations are format-specific and must not perform error
        mapping: any exception raised here is wrapped into ``ConfigError``
        by ``load``. An implementation may replace a parser error that
        can quote the file with a clean one. That is not mapping: the
        replacement is still wrapped by ``load``.

        Args:
            content: Raw file content.

        Returns:
            Parsed configuration as a dictionary.
        """

    def _parse_failure_detail(self, _error: Exception, /) -> str:
        """Return text to add to the ``Failed to parse <path>`` message.

        Internal to reaDE: only its own loaders override this. It is not
        an extender hook, it is not pinned, and it may change at any time.

        Args:
            _error: The exception ``_parse_content`` raised.

        Returns:
            Text that is safe to show, so never any file content. Empty,
            the default, adds nothing to the message.
        """
        return ""
