"""Engine-factory + entry-point class for the limewood-observability DB tier.

This module owns *all* knowledge of "where do we connect to" and "how do we
build the schema". Everything else (repositories) takes a
:class:`sqlalchemy.engine.Connection`.
"""

from __future__ import annotations

import contextlib
import logging
from typing import Iterator

from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Connection, Engine

from .repository import (
    ExternalCallsRepository,
    MetricsRepository,
    RunsRepository,
)
from .schema import build_metadata

_LOGGER = logging.getLogger(__name__)


class ObservabilityConnector:
    """Single entry point for talking to the ``observability`` schema.

    Holds the engine, metadata and three repository facades. The repositories
    are stateless — safe to share across threads / coroutines.

    Construct via one of the factory class methods (don't call ``__init__``
    directly):

    * :meth:`from_engine` — caller already has an engine
    * :meth:`from_odbc` — common case for MSSQL via pyodbc
    * :meth:`from_url` — for arbitrary SQLAlchemy URLs (incl. ``sqlite://``
      for tests)
    """

    def __init__(self, engine: Engine, schema: str | None) -> None:
        self.engine: Engine = engine
        self.metadata: MetaData = build_metadata(schema=schema)
        self.runs = RunsRepository(self.metadata)
        self.metrics = MetricsRepository(self.metadata)
        self.external_calls = ExternalCallsRepository(self.metadata)

    # ------------------------------------------------------------------
    # factories
    # ------------------------------------------------------------------

    @classmethod
    def from_engine(
        cls,
        engine: Engine,
        *,
        schema: str | None = "observability",
    ) -> "ObservabilityConnector":
        return cls(engine, schema)

    @classmethod
    def from_odbc(
        cls,
        odbc_connect: str,
        *,
        schema: str | None = "observability",
        echo: bool = False,
    ) -> "ObservabilityConnector":
        """Build from an MSSQL ODBC connect string (legacy on-prem deployments)."""
        url = f"mssql+pyodbc:///?odbc_connect={odbc_connect}"
        engine = create_engine(url, echo=echo, future=True)
        return cls(engine, schema)

    @classmethod
    def from_postgres(
        cls,
        *,
        host: str,
        database: str = "observability",
        user: str,
        password: str | None = None,
        port: int = 5432,
        sslmode: str = "require",
        schema: str | None = "observability",
        echo: bool = False,
        pool_pre_ping: bool = True,
    ) -> "ObservabilityConnector":
        """Build for Azure Database for PostgreSQL Flexible Server.

        Args:
            host: e.g. ``alpenland-obs-prod-pg.postgres.database.azure.com``.
            database: Database name (default ``observability`` — created by Bicep).
            user: SQL login (e.g. ``observability_writer``) or AAD principal name.
            password: Password (omit if using AAD token via psycopg env vars).
            port: TCP port (default 5432).
            sslmode: Default ``require`` (Azure mandates TLS).
            schema: Default ``observability``.
            echo: Echo SQL statements (debug).
            pool_pre_ping: Healthcheck connections before reuse (recommended for
                Azure where idle connections are dropped after ~30min).
        """
        from urllib.parse import quote_plus

        creds = quote_plus(user)
        if password:
            creds = f"{creds}:{quote_plus(password)}"
        url = f"postgresql+psycopg://{creds}@{host}:{port}/{database}?sslmode={sslmode}"
        engine = create_engine(
            url,
            echo=echo,
            future=True,
            pool_pre_ping=pool_pre_ping,
        )
        return cls(engine, schema)

    @classmethod
    def from_url(
        cls,
        url: str,
        *,
        schema: str | None = "observability",
        echo: bool = False,
    ) -> "ObservabilityConnector":
        """Generic factory. ``sqlite:///:memory:`` is fine for tests
        (pass ``schema=None`` since SQLite has no schemas)."""
        engine = create_engine(url, echo=echo, future=True)
        return cls(engine, schema)

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    def run_migrations(self) -> None:
        """Create the schema and tables if they don't exist (idempotent)."""
        with self.engine.begin() as conn:
            self._ensure_schema(conn)
            self.metadata.create_all(conn, checkfirst=True)
        _LOGGER.info(
            "limewood-observability-db: ensured schema=%s on %s",
            self.metadata.schema,
            self.engine.url.drivername,
        )

    def _ensure_schema(self, conn: Connection) -> None:
        """Create the SQL schema if needed (no-op on dialects without schemas)."""
        schema = self.metadata.schema
        if not schema:
            return
        dialect = self.engine.dialect.name
        if dialect == "mssql":
            conn.exec_driver_sql(
                f"IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = N'{schema}') "
                f"EXEC('CREATE SCHEMA [{schema}]');"
            )
        elif dialect == "postgresql":
            conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        # other dialects: silently skip — create_all will fail loudly if the
        # schema is actually required and missing.

    @contextlib.contextmanager
    def connect(self) -> Iterator[Connection]:
        """Convenience: yield a transactional :class:`Connection`.

        ::

            with conn.connect() as c:
                conn.runs.insert(c, record)
                conn.metrics.bulk_insert(c, samples)
        """
        with self.engine.begin() as c:
            yield c

    def dispose(self) -> None:
        self.engine.dispose()
