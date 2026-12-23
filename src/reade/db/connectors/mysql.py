"""MySQL database connector."""

from typing import TYPE_CHECKING, Any, ClassVar

from reade.core.base.connector import ConnectionBase
from reade.core.enums.db_type import DbType
from reade.core.errors.db import DbError
from reade.db._retry import connect_with_retry

if TYPE_CHECKING:
    import pymysql
else:
    try:
        import pymysql
    except ModuleNotFoundError:  # driver ships as the 'mysql' extra
        pymysql = None


class MysqlConnector(ConnectionBase["pymysql.connections.Connection[Any]"]):
    """MySQL/MariaDB connector built on the ``pymysql`` driver.

    Requires the ``mysql`` extra; constructing the connector without it
    raises ``ImportError``. In a project that depends on reaDE, run
    ``uv add "reade[mysql] @ git+https://github.com/Agiwar/reaDE"``; in a
    clone of the repository, run ``uv sync --extra mysql``. For both server
    drivers, name ``all`` instead of ``mysql``.

    Connections are opened in autocommit mode: each ``execute()`` statement
    is atomic and immediately durable — pymysql defaults autocommit off,
    and without it writes through the seam would vanish at ``close()``.
    Callers needing transactional control can manage it through the
    ``connection`` property.

    Transient connect failures can be retried (``connect_attempts`` /
    ``retry_backoff``); ``execute()`` and ``ping()`` are never retried.

    Example:
        >>> with MysqlConnector(
        ...     host="localhost", database="app", user="app", password="..."
        ... ) as connector:
        ...     connector.ping()
        True

    Stability: stable.
    """

    db_type: ClassVar[DbType] = DbType.MYSQL

    def __init__(
        self,
        host: str,
        database: str,
        user: str,
        password: str,
        port: int = 3306,
        connect_timeout: int | None = None,
        connect_attempts: int = 1,
        retry_backoff: float = 0.5,
        *,
        charset: str | None = None,
        ssl_ca: str | None = None,
        ssl_cert: str | None = None,
        ssl_key: str | None = None,
        ssl_verify_cert: bool | None = None,
        ssl_verify_identity: bool | None = None,
    ) -> None:
        """Initialize the connector.

        Connection options mirror pymysql's own parameter names. An
        unset option (``None``) is omitted from the driver call
        entirely, so pymysql's defaults keep applying; an explicit
        ``False`` on a boolean option is forwarded as a real value,
        never treated as unset.

        Args:
            host: Server hostname or IP address.
            database: Name of the database to connect to.
            user: Login user name.
            password: Login password.
            port: Server port. Defaults to MySQL's standard 3306.
            connect_timeout: Per-attempt connection timeout in seconds.
                ``None`` keeps the driver default — pymysql uses 10
                seconds.
            connect_attempts: Total connect() attempts; 1 (the default)
                means no retry.
            retry_backoff: Delay before the second attempt, in seconds;
                doubles after each subsequent failure.
            charset: Connection character set (e.g. ``utf8mb4``).
            ssl_ca: Path to the CA certificate file used to verify the
                server.
            ssl_cert: Path to the client certificate file.
            ssl_key: Path to the client private key file.
            ssl_verify_cert: Verify the server certificate against the
                CA. ``False`` disables verification (forwarded, not
                omitted).
            ssl_verify_identity: Also verify that the server hostname
                matches the certificate. Effective only together with
                ``ssl_ca`` — without a CA, pymysql forces hostname
                checking off, so this option alone is a silent no-op.

        Raises:
            ImportError: If the ``pymysql`` driver is not installed
                (install the ``mysql`` extra).
            ValueError: If ``connect_attempts`` is less than 1.
        """
        super().__init__()
        if pymysql is None:
            raise ImportError(
                "MySQL support requires the 'mysql' extra. "
                "In a project that depends on reaDE: "
                'uv add "reade[mysql] @ git+https://github.com/Agiwar/reaDE". '
                "In a clone of the repository: uv sync --extra mysql. "
                "For both server drivers, name 'all' instead of 'mysql'."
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
        self._charset = charset
        self._ssl_ca = ssl_ca
        self._ssl_cert = ssl_cert
        self._ssl_key = ssl_key
        self._ssl_verify_cert = ssl_verify_cert
        self._ssl_verify_identity = ssl_verify_identity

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
                retry_on=(pymysql.MySQLError,),
            )
        except pymysql.MySQLError as e:
            raise DbError(
                f"Failed to connect to MySQL database {self._database!r} "
                f"at {self._host}:{self._port}"
            ) from e

    def _open(self) -> "pymysql.connections.Connection[Any]":
        """Open one driver connection (a single attempt, no mapping)."""
        kwargs: dict[str, Any] = {
            "host": self._host,
            "port": self._port,
            "database": self._database,
            "user": self._user,
            "password": self._password,
            "autocommit": True,
        }
        kwargs.update(
            {
                key: value
                for key, value in (
                    ("connect_timeout", self._connect_timeout),
                    ("charset", self._charset),
                    ("ssl_ca", self._ssl_ca),
                    ("ssl_cert", self._ssl_cert),
                    ("ssl_key", self._ssl_key),
                    ("ssl_verify_cert", self._ssl_verify_cert),
                    ("ssl_verify_identity", self._ssl_verify_identity),
                )
                if value is not None
            }
        )
        return pymysql.connect(**kwargs)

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
        except pymysql.MySQLError as e:
            raise DbError("Failed to close MySQL connection") from e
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
        pymysql %-formats the statement whenever parameters are present,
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
                cursor.execute(sql, params)
                # description is the no-result-set signal across drivers;
                # gate on it rather than trusting fetch semantics.
                if cursor.description is None:
                    return []
                rows = cursor.fetchall()
        except pymysql.MySQLError as e:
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
            with self._connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except pymysql.MySQLError:
            return False
        return True
