"""Config loader protocol for loading configuration files."""

from pathlib import Path
from typing import Any, Protocol


class ConfigLoader(Protocol):
    """Protocol for loading configuration files into dictionaries.

    Implementations handle specific formats (YAML, JSON, CSV).
    The loader is format-aware but content-agnostic.

    Stability: stable.
    """

    def load(self, path: Path, /) -> dict[str, Any]:
        """Load configuration file and return parsed content.

        Args:
            path: Path to the configuration file.

        Returns:
            Parsed configuration as a dictionary.

        Raises:
            OSError: If the file cannot be read (including
                ``FileNotFoundError``); passed through unchanged.
            ConfigError: If the loader does not handle the file's format,
                or the content cannot be parsed. For parse failures the
                original parser exception is attached as the cause
                (``raise ... from``). A loader whose parser can quote the
                file in its errors may attach a clean replacement
                instead, which holds no file content.
        """
        ...
