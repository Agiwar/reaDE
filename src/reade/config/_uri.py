"""URI-style connection-string expansion for the typed config models.

A ``uri`` key in a model's input — from a config file, an env override,
or direct construction — expands before validation into the
who-and-where fields a URI encodes (host, port, user, password,
database) plus allowlisted option query parameters. The key is
consumed: models never retain the URI string, so the composite secret
cannot leak through reprs, dumps, or validation-error echoes. Expansion
errors name components, fields, and allowed parameters in fixed words and
never contain text taken from the URI. The URL parser's own errors can
quote the URI, so they are replaced, not chained.

Placement note (per the standing placement rule): the expansion speaks
only neutral vocabulary — stdlib plus core types — but config/ is its
sole consumer, so it lives here; core placement would be legal but
unnecessary.
"""

from contextlib import suppress
from typing import Any, Final
from urllib.parse import SplitResult, parse_qsl, unquote, urlsplit

from reade.core.enums.db_type import DbType
from reade.core.errors.config import ConfigError
from reade.core.models.db_metadata import DB_METADATA_REGISTRY

_WHO_WHERE: Final[dict[DbType, frozenset[str]]] = {
    DbType.SQLITE: frozenset({"database"}),
    DbType.POSTGRESQL: frozenset({"host", "port", "user", "password", "database"}),
    DbType.MYSQL: frozenset({"host", "port", "user", "password", "database"}),
}

_QUERY_ALLOWLIST: Final[dict[DbType, frozenset[str]]] = {
    DbType.SQLITE: frozenset(),
    DbType.POSTGRESQL: frozenset({"sslmode", "sslrootcert", "sslcert", "sslkey"}),
    DbType.MYSQL: frozenset(
        {
            "charset",
            "ssl_ca",
            "ssl_cert",
            "ssl_key",
            "ssl_verify_cert",
            "ssl_verify_identity",
        }
    ),
}


def expand_uri(data: dict[str, Any], *, db_type: DbType) -> dict[str, Any]:
    """Expand a ``uri`` key into the fields it encodes.

    Args:
        data: The model's raw input mapping, before validation.
        db_type: The backend whose URI dialect applies; its plain
            scheme comes from ``DB_METADATA_REGISTRY``.

    Returns:
        ``data`` unchanged when it carries no ``uri`` key; otherwise a
        new mapping with ``uri`` consumed and its components placed as
        plain fields. Query-parameter values stay raw strings —
        coercion belongs to model validation, as with env overrides.

    Raises:
        ConfigError: If the URI is not a string or cannot be parsed, its
            scheme is not this backend's plain scheme, a who-and-where
            key is also set explicitly, a required component is missing
            or empty, or a query parameter is unknown, duplicated, or
            also set explicitly. Messages say what to change and never
            contain text taken from the URI; no parser error is
            attached as cause or context.
    """
    if "uri" not in data:
        return data
    uri = data["uri"]
    scheme = DB_METADATA_REGISTRY[db_type].uri_scheme
    start = f"{scheme}:///" if db_type is DbType.SQLITE else f"{scheme}://"
    if not isinstance(uri, str):
        raise ConfigError(f"'uri' must be a string that starts with {start}")
    remaining = {key: value for key, value in data.items() if key != "uri"}
    overlap = sorted(_WHO_WHERE[db_type] & remaining.keys())
    if overlap:
        raise ConfigError(
            "'uri' encodes the connection's who and where; remove the "
            f"explicit key(s) {overlap} or drop 'uri'"
        )
    # The parser's error can quote the URI, and raising inside an except
    # block would keep it as context. So raise only after it is gone.
    parsed: SplitResult | None = None
    with suppress(ValueError):
        parsed = urlsplit(uri)
    if parsed is None:
        raise ConfigError(
            "'uri' cannot be parsed; percent-encode special characters in the "
            "user and password, and use square brackets only around an IPv6 host"
        )
    if "+" in parsed.scheme:
        raise ConfigError(
            f"'uri' has a driver-qualified scheme; start it with the plain {start}"
        )
    if not parsed.scheme:
        raise ConfigError(f"'uri' is not a valid connection URI; start it with {start}")
    if parsed.scheme != scheme:
        raise ConfigError(
            "'uri' has no scheme, or one that does not match this backend; "
            f"start it with {start}"
        )
    if parsed.fragment:
        raise ConfigError(
            "'uri' takes no fragment; remove the '#' and what follows it, or "
            "percent-encode a '#' that belongs to a value as %23"
        )
    if db_type is DbType.SQLITE:
        remaining.update(_sqlite_components(parsed))
    else:
        remaining.update(_server_components(parsed, remaining, db_type))
    return remaining


def _sqlite_components(parsed: SplitResult) -> dict[str, Any]:
    """Extract the database path from a ``sqlite:///path`` URI."""
    if parsed.netloc or not parsed.path.startswith("/"):
        raise ConfigError("'uri' takes no host for sqlite; use the sqlite:///path form")
    if parsed.query:
        raise ConfigError(
            "'uri' takes no query parameters for sqlite; remove them, or "
            "percent-encode a '?' that belongs to the path as %3F"
        )
    database = unquote(parsed.path[1:])
    if not database:
        raise ConfigError(
            "'uri' is missing its database component; use the sqlite:///path form"
        )
    return {"database": database}


def _server_components(
    parsed: SplitResult, remaining: dict[str, Any], db_type: DbType
) -> dict[str, Any]:
    """Extract who-and-where plus allowlisted options from a server URI."""
    # Same rule as for the split: the parser's error can quote the URI.
    port: int | None = None
    port_is_valid = False
    with suppress(ValueError):
        port = parsed.port
        port_is_valid = True
    if not port_is_valid:
        raise ConfigError(
            "'uri' has an invalid port; use a number from 0 to 65535 or leave "
            "it out, and percent-encode special characters in the user and "
            "password"
        )
    user = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    host = parsed.hostname or ""
    database = unquote(parsed.path.removeprefix("/"))
    for name, value in (
        ("user", user),
        ("password", password),
        ("host", host),
        ("database", database),
    ):
        if not value:
            raise ConfigError(
                f"'uri' is missing its {name} component; after the scheme, "
                "write user:password@host/database"
            )
    if "/" in database:
        raise ConfigError(
            "the database component of 'uri' must be a single path segment; "
            "remove the extra '/'"
        )
    expanded: dict[str, Any] = {
        "host": host,
        "user": user,
        "password": password,
        "database": database,
    }
    if port is not None:
        expanded["port"] = port
    expanded.update(_query_options(parsed.query, remaining, db_type))
    return expanded


def _query_options(
    query: str, remaining: dict[str, Any], db_type: DbType
) -> dict[str, Any]:
    """Map allowlisted query parameters onto option fields, raw strings."""
    allow = _QUERY_ALLOWLIST[db_type]
    options: dict[str, Any] = {}
    for key, value in parse_qsl(query, keep_blank_values=True):
        if key not in allow:
            raise ConfigError(
                "'uri' has an unknown URI query parameter; allowed for this "
                f"backend: {sorted(allow)}"
            )
        if key in options:
            raise ConfigError(
                "'uri' has a duplicate URI query parameter; give each one once"
            )
        if key in remaining:
            raise ConfigError(
                "'uri' has a query parameter that conflicts with the explicit "
                "key of the same name; remove one of the two"
            )
        options[key] = value
    return options
