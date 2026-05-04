"""Repository tests against in-memory SQLite (schema-portable check)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from alpenland_observability_db import (
    ExternalCallRecord,
    MetricSample,
    ObservabilityConnector,
    RunFinish,
    RunRecord,
)


@pytest.fixture
def conn() -> ObservabilityConnector:
    c = ObservabilityConnector.from_url("sqlite:///:memory:", schema=None)
    c.run_migrations()
    return c


def _now() -> datetime:
    return datetime(2026, 5, 4, 10, 0, 0)


def test_runs_insert_then_finish(conn: ObservabilityConnector) -> None:
    record = RunRecord(
        run_id="01HXY00000000000000000RUN1",
        tool_name="doc_search",
        app_env="dev",
        started_at=_now(),
        tool_version="3.0.0",
        host="container-abc",
    )
    finish = RunFinish(
        run_id=record.run_id,
        finished_at=_now() + timedelta(seconds=42),
        duration_ms=42_000,
        success=True,
        metrics={"docs_added": 17, "docs_skipped_duplicate": 3},
    )

    with conn.connect() as c:
        conn.runs.insert(c, record)
        conn.runs.finish(c, finish)

    table = conn.metadata.tables["runs"]
    with conn.connect() as c:
        rows = list(c.execute(select(table)))
    assert len(rows) == 1
    row = rows[0]._mapping
    assert row["run_id"] == record.run_id
    assert row["tool_name"] == "doc_search"
    assert row["success"] is True
    assert row["duration_ms"] == 42_000
    assert json.loads(row["metrics_json"]) == {
        "docs_added": 17,
        "docs_skipped_duplicate": 3,
    }


def test_runs_finish_truncates_long_error_messages(
    conn: ObservabilityConnector,
) -> None:
    record = RunRecord(
        run_id="01HXY00000000000000000RUN2",
        tool_name="doc_search",
        app_env="dev",
        started_at=_now(),
    )
    long_msg = "X" * 5000
    finish = RunFinish(
        run_id=record.run_id,
        finished_at=_now(),
        duration_ms=1,
        success=False,
        error_class="EnaioAuthError",
        error_message=long_msg,
    )
    with conn.connect() as c:
        conn.runs.insert(c, record)
        conn.runs.finish(c, finish)

    table = conn.metadata.tables["runs"]
    with conn.connect() as c:
        row = c.execute(select(table)).one()._mapping
    assert row["error_message"].endswith("...")
    assert len(row["error_message"]) == 2000


def test_metrics_bulk_insert(conn: ObservabilityConnector) -> None:
    samples = [
        MetricSample(
            run_id="r1",
            tool_name="doc_search",
            metric_name="docs_added",
            metric_value=5,
            sampled_at=_now(),
            dims={"pipeline": "rebe"},
        ),
        MetricSample(
            run_id="r1",
            tool_name="doc_search",
            metric_name="docs_added",
            metric_value=12,
            sampled_at=_now(),
            dims={"pipeline": "cn"},
        ),
    ]
    with conn.connect() as c:
        n = conn.metrics.bulk_insert(c, samples)
    assert n == 2

    table = conn.metadata.tables["metric_samples"]
    with conn.connect() as c:
        rows = list(c.execute(select(table)))
    assert {json.loads(r._mapping["dims_json"])["pipeline"] for r in rows} == {
        "rebe",
        "cn",
    }


def test_metrics_bulk_insert_empty_is_zero(conn: ObservabilityConnector) -> None:
    with conn.connect() as c:
        assert conn.metrics.bulk_insert(c, []) == 0


def test_external_calls_bulk_insert(conn: ObservabilityConnector) -> None:
    calls = [
        ExternalCallRecord(
            run_id="r1",
            tool_name="doc_search",
            target="enaio",
            operation="documents/search",
            duration_ms=120,
            success=True,
            http_status=200,
            started_at=_now(),
        ),
        ExternalCallRecord(
            run_id="r1",
            tool_name="doc_search",
            target="enaio",
            operation="documents/search",
            duration_ms=5,
            success=False,
            http_status=500,
            error_message="boom",
            started_at=_now(),
        ),
    ]
    with conn.connect() as c:
        n = conn.external_calls.bulk_insert(c, calls)
    assert n == 2


def test_run_migrations_is_idempotent(conn: ObservabilityConnector) -> None:
    conn.run_migrations()  # already ran in fixture; second call must not raise
    conn.run_migrations()
