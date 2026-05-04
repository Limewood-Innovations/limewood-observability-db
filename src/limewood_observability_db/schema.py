"""SQLAlchemy table definitions for the ``observability`` schema.

The schema runs on three backends:

* **PostgreSQL** (production target — Azure Database for PostgreSQL Flexible
  Server). ``metrics_json`` / ``dims_json`` are ``JSONB`` (indexable + queryable).
* **MSSQL** (legacy / `datapool01` deployments — kept for backwards-compat).
  JSON fields are plain ``NVARCHAR(MAX)``.
* **SQLite** (tests). JSON fields are plain ``TEXT``.

We use ``with_variant()`` so one Python schema definition produces the
right native types per dialect.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB


def build_metadata(schema: str | None = "observability") -> MetaData:
    """Build a fresh :class:`MetaData` with all tables bound to ``schema``.

    SQLite doesn't support schemas — pass ``schema=None`` for tests.
    """
    md = MetaData(schema=schema)

    # JSONB on Postgres, plain TEXT elsewhere
    json_type = Text().with_variant(JSONB(), "postgresql")
    json_short_type = String(512).with_variant(JSONB(), "postgresql")

    # Auto-incrementing 64-bit PK: SERIAL on Postgres, IDENTITY on MSSQL,
    # plain INTEGER on SQLite.
    bigint_pk = BigInteger().with_variant(Integer, "sqlite")

    Table(
        "runs",
        md,
        Column("run_id", String(26), primary_key=True),  # ULID
        Column("tool_name", String(64), nullable=False),
        Column("tool_version", String(40), nullable=True),
        Column("app_env", String(16), nullable=False),
        Column("host", String(128), nullable=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Column("finished_at", DateTime(timezone=True), nullable=True),
        Column("duration_ms", Integer, nullable=True),
        Column("success", Boolean, nullable=True),  # NULL while running
        Column("error_class", String(128), nullable=True),
        Column("error_message", String(2000), nullable=True),
        Column("metrics_json", json_type, nullable=True),
        Column("parent_run_id", String(26), nullable=True),
        Index("ix_runs_tool_started", "tool_name", "started_at"),
        Index("ix_runs_env_started", "app_env", "started_at"),
    )

    Table(
        "metric_samples",
        md,
        Column("sample_id", bigint_pk, primary_key=True, autoincrement=True),
        Column("run_id", String(26), nullable=False),
        Column("tool_name", String(64), nullable=False),
        Column("metric_name", String(128), nullable=False),
        Column("metric_value", Float, nullable=False),
        Column("dims_json", json_short_type, nullable=True),
        Column("sampled_at", DateTime(timezone=True), nullable=False),
        Index("ix_metrics_tool_name_time", "tool_name", "metric_name", "sampled_at"),
        Index("ix_metrics_run_id", "run_id"),
    )

    Table(
        "external_calls",
        md,
        Column("call_id", bigint_pk, primary_key=True, autoincrement=True),
        Column("run_id", String(26), nullable=False),
        Column("tool_name", String(64), nullable=False),
        Column("target", String(64), nullable=False),
        Column("operation", String(128), nullable=False),
        Column("http_status", SmallInteger, nullable=True),
        Column("duration_ms", Integer, nullable=False),
        Column("success", Boolean, nullable=False),
        Column("error_message", String(512), nullable=True),
        Column("started_at", DateTime(timezone=True), nullable=False),
        Index("ix_extcalls_target_time", "target", "started_at"),
        Index("ix_extcalls_run_id", "run_id"),
    )

    return md
