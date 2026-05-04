"""Typed repository classes for inserting observability data.

Each repository wraps a single SQLAlchemy :class:`Table` and exposes the
narrow set of operations the rest of the stack actually needs (insert,
update, bulk_insert). Reads are explicitly **not** in scope — those run
out of PowerBI / KQL / ad-hoc SQL.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Mapping

from sqlalchemy import MetaData, Table
from sqlalchemy.engine import Connection


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    tool_name: str
    app_env: str
    started_at: datetime
    tool_version: str | None = None
    host: str | None = None
    parent_run_id: str | None = None


@dataclass(frozen=True)
class RunFinish:
    run_id: str
    finished_at: datetime
    duration_ms: int
    success: bool
    error_class: str | None = None
    error_message: str | None = None
    metrics: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MetricSample:
    run_id: str
    tool_name: str
    metric_name: str
    metric_value: float
    sampled_at: datetime
    dims: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ExternalCallRecord:
    run_id: str
    tool_name: str
    target: str
    operation: str
    duration_ms: int
    success: bool
    started_at: datetime
    http_status: int | None = None
    error_message: str | None = None


def _table(metadata: MetaData, name: str) -> Table:
    """Resolve a :class:`Table` by short name regardless of the schema prefix."""
    if metadata.schema:
        return metadata.tables[f"{metadata.schema}.{name}"]
    return metadata.tables[name]


class RunsRepository:
    """``observability.runs`` — one row per job-run."""

    def __init__(self, metadata: MetaData) -> None:
        self._table = _table(metadata, "runs")

    def insert(self, conn: Connection, record: RunRecord) -> None:
        conn.execute(
            self._table.insert().values(
                run_id=record.run_id,
                tool_name=record.tool_name,
                tool_version=record.tool_version,
                app_env=record.app_env,
                host=record.host,
                started_at=record.started_at,
                parent_run_id=record.parent_run_id,
            )
        )

    def finish(self, conn: Connection, finish: RunFinish) -> None:
        truncated_message = (
            finish.error_message[:1997] + "..."
            if finish.error_message and len(finish.error_message) > 2000
            else finish.error_message
        )
        conn.execute(
            self._table.update()
            .where(self._table.c.run_id == finish.run_id)
            .values(
                finished_at=finish.finished_at,
                duration_ms=finish.duration_ms,
                success=finish.success,
                error_class=finish.error_class,
                error_message=truncated_message,
                metrics_json=json.dumps(dict(finish.metrics)) if finish.metrics else None,
            )
        )


class MetricsRepository:
    """``observability.metric_samples`` — counter time-series."""

    def __init__(self, metadata: MetaData) -> None:
        self._table = _table(metadata, "metric_samples")

    def bulk_insert(self, conn: Connection, samples: Iterable[MetricSample]) -> int:
        rows = [
            {
                "run_id": s.run_id,
                "tool_name": s.tool_name,
                "metric_name": s.metric_name,
                "metric_value": float(s.metric_value),
                "dims_json": json.dumps(dict(s.dims)) if s.dims else None,
                "sampled_at": s.sampled_at,
            }
            for s in samples
        ]
        if not rows:
            return 0
        conn.execute(self._table.insert(), rows)
        return len(rows)


class ExternalCallsRepository:
    """``observability.external_calls`` — outbound HTTP/DB call ledger."""

    def __init__(self, metadata: MetaData) -> None:
        self._table = _table(metadata, "external_calls")

    def bulk_insert(self, conn: Connection, calls: Iterable[ExternalCallRecord]) -> int:
        rows = [
            {
                "run_id": c.run_id,
                "tool_name": c.tool_name,
                "target": c.target,
                "operation": c.operation,
                "http_status": c.http_status,
                "duration_ms": c.duration_ms,
                "success": c.success,
                "error_message": (
                    c.error_message[:509] + "..."
                    if c.error_message and len(c.error_message) > 512
                    else c.error_message
                ),
                "started_at": c.started_at,
            }
            for c in calls
        ]
        if not rows:
            return 0
        conn.execute(self._table.insert(), rows)
        return len(rows)
