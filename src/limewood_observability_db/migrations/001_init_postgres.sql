-- limewood-observability-db — initial schema (PostgreSQL flavour).
--
-- Idempotent: re-running on an existing schema is a no-op.
-- Native equivalent of the T-SQL `001_init.sql`. The Python side
-- (sqlalchemy) creates the same tables programmatically via
-- ``MetaData.create_all()`` — this file is the human/operator-readable
-- canonical reference and the script the DBA can audit.
--
-- Differences from the MSSQL version:
--   * `BIGSERIAL` instead of `BIGINT IDENTITY`
--   * `JSONB` for `metrics_json` / `dims_json` (queryable + indexable)
--   * `BOOLEAN` instead of `BIT`
--   * `VARCHAR` instead of `NVARCHAR`
--   * `TIMESTAMPTZ` instead of `DATETIME2` (timezone-aware)
--   * `INSERT ... ON CONFLICT` for idempotency

CREATE SCHEMA IF NOT EXISTS observability;

-- ------------------------------------------------------------------
-- runs
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS observability.runs (
    run_id          VARCHAR(26)   NOT NULL PRIMARY KEY,
    tool_name       VARCHAR(64)   NOT NULL,
    tool_version    VARCHAR(40),
    app_env         VARCHAR(16)   NOT NULL,
    host            VARCHAR(128),
    started_at      TIMESTAMPTZ   NOT NULL,
    finished_at     TIMESTAMPTZ,
    duration_ms     INTEGER,
    success         BOOLEAN,                 -- NULL while running
    error_class     VARCHAR(128),
    error_message   VARCHAR(2000),
    metrics_json    JSONB,                   -- queryable: WHERE metrics_json->>'docs_added' > '100'
    parent_run_id   VARCHAR(26)
);

CREATE INDEX IF NOT EXISTS ix_runs_tool_started
    ON observability.runs (tool_name, started_at DESC);
CREATE INDEX IF NOT EXISTS ix_runs_env_started
    ON observability.runs (app_env, started_at DESC);
-- GIN index lets us query inside metrics_json efficiently.
CREATE INDEX IF NOT EXISTS ix_runs_metrics_gin
    ON observability.runs USING GIN (metrics_json);

-- ------------------------------------------------------------------
-- metric_samples
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS observability.metric_samples (
    sample_id       BIGSERIAL     NOT NULL PRIMARY KEY,
    run_id          VARCHAR(26)   NOT NULL,
    tool_name       VARCHAR(64)   NOT NULL,
    metric_name     VARCHAR(128)  NOT NULL,
    metric_value    DOUBLE PRECISION NOT NULL,
    dims_json       JSONB,
    sampled_at      TIMESTAMPTZ   NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_metrics_tool_name_time
    ON observability.metric_samples (tool_name, metric_name, sampled_at DESC);
CREATE INDEX IF NOT EXISTS ix_metrics_run_id
    ON observability.metric_samples (run_id);
CREATE INDEX IF NOT EXISTS ix_metrics_dims_gin
    ON observability.metric_samples USING GIN (dims_json);

-- ------------------------------------------------------------------
-- external_calls
-- ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS observability.external_calls (
    call_id         BIGSERIAL     NOT NULL PRIMARY KEY,
    run_id          VARCHAR(26)   NOT NULL,
    tool_name       VARCHAR(64)   NOT NULL,
    target          VARCHAR(64)   NOT NULL,
    operation       VARCHAR(128)  NOT NULL,
    http_status     SMALLINT,
    duration_ms     INTEGER       NOT NULL,
    success         BOOLEAN       NOT NULL,
    error_message   VARCHAR(512),
    started_at      TIMESTAMPTZ   NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_extcalls_target_time
    ON observability.external_calls (target, started_at DESC);
CREATE INDEX IF NOT EXISTS ix_extcalls_run_id
    ON observability.external_calls (run_id);

-- ------------------------------------------------------------------
-- v_runs_24h — default dashboard source
-- ------------------------------------------------------------------
CREATE OR REPLACE VIEW observability.v_runs_24h AS
SELECT  tool_name,
        app_env,
        COUNT(*)                                                AS runs,
        SUM(CASE WHEN success IS TRUE THEN 1 ELSE 0 END)        AS successes,
        SUM(CASE WHEN success IS FALSE THEN 1 ELSE 0 END)       AS failures,
        AVG(duration_ms)                                        AS avg_duration_ms,
        MAX(started_at)                                         AS last_run
FROM    observability.runs
WHERE   started_at >= NOW() - INTERVAL '24 hours'
GROUP BY tool_name, app_env;
