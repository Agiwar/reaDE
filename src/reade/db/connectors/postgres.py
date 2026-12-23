"""PostgreSQL database connector."""

from typing import TYPE_CHECKING, Any, ClassVar, cast

from reade.core.base.connector import ConnectionBase
from reade.core.enums.db_type import DbType
from reade.core.errors.db import DbError
from reade.db._retry import connect_with_retry

if TYPE_CHECKING:
    import psycopg
else:
    try:
        import psycopg
    except ModuleNotFoundError:  # driver ships as the 'postgres' extra
        psycopg = None


class PostgresConnector(ConnectionBase["psycopg.Connection[tuple[Any, ...]]"]):
    """PostgreSQL connector built on the ``psycopg`` (v3) driver.

    Requires the ``postgres`` extra; constructing the connector without it
    raises ``ImportError``. In a project that depends on reaDE, run
    ``uv add "reade[postgres] @ git+https://github.com/Agiwar/reaDE"``; in a
    clone of the repository, run ``uv sync --extra postgres``. For both server
    drivers, name ``all`` instead of ``postgres``.

    Connections are opened in autocommit mode: each ``execute()`` statement
    is independent, so a failed statement never leaves the connection in a
    failed-transaction state that would poison subsequent statements or
    health checks. Callers needing transactional control can manage it
    through the ``connection`` property.

    Transient connect failures can be retried (``connect_attempts`` /
    ``retry_backoff``); ``execute()`` and ``ping()`` are never retried.

    Example:
        >>> with PostgresConnector(
        ...     host="localhost", database="app", user="app", password="..."
        ... ) as connector:
        ...     connector.ping()
        True

    Stability: stable.
    """

    db_type: ClassVar[DbType] = DbType.POSTGRESQL

    def __init__(
        self,
        host: str,
        database: str,
        user: str,
        password: str,
        port: int = 5432,
        connect_timeout: int | None = None,
        connect_attempts: int = 1,
        retry_backoff: float = 0.5,
        *,
        sslmode: str | None = None,
        sslrootcert: str | None = None,
        sslcert: str | None = None,
        sslkey: str | None = None,
    ) -> None:
        """Initialize the connector.

        TLS options mirror libpq's own parameter names. An unset option
        (``None``) is omitted from the driver call entirely, so libpq's
        defaults — including its standard environment variables
        (``PGSSLMODE``, ``PGSSLROOTCERT``, …) — keep applying.

        Args:
            host: Server hostname or IP address.
            database: Name of the database to connect to.
            user: Login role name.
            password: Login password.
            port: Server port. Defaults to PostgreSQL's standard 5432.
            connect_timeout: Per-attempt connection timeout in seconds.
                ``None`` keeps the driver default — libpq waits
                indefinitely, so bounded retry *time* (not just bounded
                attempts) requires setting this.
            connect_attempts: Total connect() attempts; 1 (the default)
                means no retry.
            retry_backoff: Delay before the second attempt, in seconds;
                doubles after each subsequent failure.
            sslmode: libpq TLS mode (e.g. ``require``, ``verify-full``).
            sslrootcert: Path to the CA certificate file used to verify
                the server.
            sslcert: Path to the client certificate file.
            sslkey: Path to the client private key file.

        Raises:
            ImportError: If the ``psycopg`` driver is not installed
                (install the ``postgres`` extra).
            ValueError: If ``connect_attempts`` is less than 1.
        """
        super().__init__()
        if psycopg is None:
            raise ImportError(
                "PostgreSQL support requires the 'postgres' extra. "
                "In a project that depends on reaDE: "
                'uv add "reade[postgres] @ git+https://github.com/Agiwar/reaDE". '
                "In a clone of the repository: uv sync --extra postgres. "
                "For both server drivers, name 'all' instead of 'postgres'."
            )
        if connect_attempts < 1:
            raise ValueError(f"connect_attempts must be >= 1, got {connect_attempts}")
        self._host = host
        self._database = database
        self._user = user
        self._password = password
        self._port = port
        self._connect_timeout = connect_timeout
        self._connect_attempts = connect_attempts
        self._retry_backoff = retry_backoff
        self._sslmode = sslmode
        self._sslrootcert = sslrootcert
        self._sslcert = sslcert
        self._sslkey = sslkey

    def connect(self) -> None:
        """Establish the connection, retrying transient failures.

        Connecting an already-connected connector is a no-op. Failed
        attempts are retried up to ``connect_attempts`` with doubling
        backoff; only connection establishment is retried, never
        statement execution.

        Raises:
            DbError: If the server cannot be reached or rejects the
                connection on the final attempt.
        """
        if self._connection is not None:
            return
        try:
            self._connection = connect_with_retry(
                self._open,
                attempts=self._connect_attempts,
                backoff=self._retry_backoff,
                retry_on=(psycopg.Error,),
            )
        except psycopg.Error as e:
            raise DbError(
                f"Failed to connect to PostgreSQL database {self._database!r} "
                f"at {self._host}:{self._port}"
            ) from e

    def _open(self) -> "psycopg.Connection[tuple[Any, ...]]":
        """Open one driver connection (a single attempt, no mapping)."""
        kwargs: dict[str, Any] = {
            "host": self._host,
            "port": self._port,
            "dbname": self._database,
            "user": self._user,
            "password": self._password,
            "autocommit": True,
        }
        kwargs.update(
            {
                key: value
                for key, value in (
                    ("connect_timeout", self._connect_timeout),
                    ("sslmode", self._sslmode),
                    ("sslrootcert", self._sslrootcert),
                    ("sslcert", self._sslcert),
                    ("sslkey", self._sslkey),
                )
                if value is not None
            }
        )
        return psycopg.connect(**kwargs)

    def close(self) -> None:
        """Close the connection.

        Closing an unconnected or already-closed connection is a no-op.

        Raises:
            DbError: If the driver fails to close the connection.
        """
        if self._connection is None:
            return
        try:
            self._connection.close()
        except psycopg.Error as e:
            raise DbError("Failed to close PostgreSQL connection") from e
        self._connection = None

    def is_connected(self) -> bool:
        """Check if the connection is active.

        Only consults local state; use ping() for an end-to-end check.

        Returns:
            True if connected, False otherwise.
        """
        return self._connection is not None

    def execute(
        self, sql: str, params: dict[str, Any] | None = None, /
    ) -> list[tuple[Any, ...]]:
        """Execute a SQL statement and return all result rows, materialized.

        Statements without a result set (DDL, INSERT) return an empty
        list. Falsy ``params`` are normalized to no-parameters before
        the driver call, per the ``ConnectionInterface`` contract —
        psycopg %-formats the statement whenever parameters are present,
        which would corrupt a literal ``%``.

        Args:
            sql: The SQL statement to execute, with pyformat
                (``%(key)s``) placeholders for any bound parameters.
            params: Values for the statement's placeholders, keyed by
                placeholder name. ``None`` or ``{}`` mean the statement
                binds nothing.

        Returns:
            All result rows as tuples.

        Raises:
            NotConnectedError: If the connector is not connected.
            DbError: If the driver fails to execute the statement or
                fetch its results.
        """
        if not params:
            params = None
        try:
            with self.connection.cursor() as cursor:
                # psycopg types queries as LiteralString (PEP 675) to
                # steer callers toward static SQL; this seam's frozen
                # contract takes runtime str. The cast bridges checkers
                # that enforce the literal-only signature (pyright);
                # mypy accepts the call either way.
                cursor.execute(cast("Any", sql), params)
                # Fetching after a statement with no result set raises in
                # psycopg (unlike sqlite3); description is the seam-safe
                # signal that rows exist.
                if cursor.description is None:
                    return []
                rows = cursor.fetchall()
        except psycopg.Error as e:
            raise DbError("Failed to execute SQL statement") from e
        return [tuple(row) for row in rows]

    def ping(self) -> bool:
        """Perform a round-trip health check (``SELECT 1``).

        Returns:
            True if the connection is healthy, False if unconnected or
            the round trip fails.
        """
        if self._connection is None:
            return False
        try:
            self._connection.execute("SELECT 1")
        except psycopg.Error:
            return False
        return True
