# alpenland-observability-db

[![ci](https://github.com/Limewood-Innovations/alpenland-observability-db/actions/workflows/ci.yml/badge.svg)](https://github.com/Limewood-Innovations/alpenland-observability-db/actions/workflows/ci.yml)

Database tier of the [[Alpenland — Observability Concept]] cold path.

Owns the **`observability` SQL schema** in `datapool01` (MSSQL) and provides
typed Python repositories for inserting/querying it.

> Consumed by the [`alpenland-observability`](https://github.com/Limewood-Innovations/alpenland-observability)
> Python library and (later) by PowerBI reports + the anomaly detection
> Function. Every Alpenland tool that runs more than once a day should
> end up writing into this schema.

## Schema

Three tables (DDL in `src/alpenland_observability_db/migrations/`):

| Table | Purpose | One row per |
|-------|---------|-------------|
| `observability.runs` | Job-run history | tool invocation |
| `observability.metric_samples` | Time-series metrics | counter emit |
| `observability.external_calls` | Outbound HTTP / DB calls | external request |

Plus the helper view `observability.v_runs_24h`.

Full schema reference: see [[Alpenland — Observability Concept]] §4.

## Install

```bash
# Tools that write to MSSQL pin the mssql extra:
pip install "alpenland-observability-db[mssql] @ git+https://github.com/Limewood-Innovations/alpenland-observability-db@v0.1.0"
```

## Usage

Construct the connector once, then hand the repository instances to the
`alpenland-observability` library's SQL exporter (or use them directly):

```python
from alpenland_observability_db import ObservabilityConnector

conn = ObservabilityConnector.from_odbc(
    odbc_connect=os.environ["DATABASE_URI"],   # the same URI doc_search already uses
    schema="observability",                    # default
)

with conn.session() as session:
    conn.runs.insert(session, run_id="01HXY…", tool_name="doc_search", ...)
    conn.metrics.bulk_insert(session, [...])
    conn.external_calls.bulk_insert(session, [...])
```

## Migrations

Migrations are plain `.sql` files (T-SQL flavour) that are idempotent
(`IF NOT EXISTS …`). Ship them with the wheel; tools run them on startup
via:

```python
conn.run_migrations()   # CREATE SCHEMA / CREATE TABLE if not exists
```

A more sophisticated migration tool (alembic) was deliberately skipped —
this schema changes maybe twice a year and the SQL is dead simple.

## Testing

Tests run against **SQLite** (in-memory). The schema is intentionally
plain enough to be portable across both, with one shim in `schema.py`
that translates the few T-SQL-only constructs to ANSI for SQLite.

```bash
pip install -e ".[dev]"
pytest -q
```
