-- alpenland-observability-db — initial schema (T-SQL / MSSQL flavour).
--
-- Idempotent: run as part of `ObservabilityConnector.run_migrations()` or
-- apply manually via sqlcmd. Re-running on an existing schema is a no-op.
--
-- The Python side (sqlalchemy) creates the same tables programmatically via
-- ``MetaData.create_all()``. This file is the human/operator-readable
-- canonical reference and the script the DBA can audit.

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = N'observability')
    EXEC('CREATE SCHEMA [observability]');
GO

IF NOT EXISTS (SELECT 1 FROM sys.tables WHERE name = N'runs' AND schema_id = SCHEMA_ID(N'observability'))
BEGIN
    CREATE TABLE observability.runs (
        run_id          NVARCHAR(26)   NOT NULL PRIMARY KEY,
        tool_name       NVARCHAR(64)   NOT NULL,
        tool_version    NVARCHAR(40)   NULL,
        app_env         NVARCHAR(16)   NOT NULL,
        host            NVARCHAR(128)  NULL,
        started_at      DATETIME2      NOT NULL,
        finished_at     DATETIME2      NULL,
        duration_ms     INT            NULL,
        success         BIT            NULL,
        error_class     NVARCHAR(128)  NULL,
        error_message   NVARCHAR(2000) NULL,
        metrics_json    NVARCHAR(MAX)  NULL,
        parent_run_id   NVARCHAR(26)   NULL
    );
    CREATE INDEX ix_runs_tool_started ON observability.runs (tool_name, started_at DESC);
    CREATE INDEX ix_runs_env_started  ON observability.runs (app_env,   started_at DESC);
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.tables WHERE name = N'metric_samples' AND schema_id = SCHEMA_ID(N'observability'))
BEGIN
    CREATE TABLE observability.metric_samples (
        sample_id       BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        run_id          NVARCHAR(26)   NOT NULL,
        tool_name       NVARCHAR(64)   NOT NULL,
        metric_name     NVARCHAR(128)  NOT NULL,
        metric_value    FLOAT          NOT NULL,
        dims_json       NVARCHAR(512)  NULL,
        sampled_at      DATETIME2      NOT NULL
    );
    CREATE INDEX ix_metrics_tool_name_time ON observability.metric_samples (tool_name, metric_name, sampled_at DESC);
    CREATE INDEX ix_metrics_run_id         ON observability.metric_samples (run_id);
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.tables WHERE name = N'external_calls' AND schema_id = SCHEMA_ID(N'observability'))
BEGIN
    CREATE TABLE observability.external_calls (
        call_id         BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        run_id          NVARCHAR(26)   NOT NULL,
        tool_name       NVARCHAR(64)   NOT NULL,
        target          NVARCHAR(64)   NOT NULL,
        operation       NVARCHAR(128)  NOT NULL,
        http_status     SMALLINT       NULL,
        duration_ms     INT            NOT NULL,
        success         BIT            NOT NULL,
        error_message   NVARCHAR(512)  NULL,
        started_at      DATETIME2      NOT NULL
    );
    CREATE INDEX ix_extcalls_target_time ON observability.external_calls (target, started_at DESC);
    CREATE INDEX ix_extcalls_run_id      ON observability.external_calls (run_id);
END;
GO

IF NOT EXISTS (SELECT 1 FROM sys.views WHERE name = N'v_runs_24h' AND schema_id = SCHEMA_ID(N'observability'))
BEGIN
    EXEC('
        CREATE VIEW observability.v_runs_24h AS
        SELECT  tool_name,
                app_env,
                COUNT(*)                                    AS runs,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) AS successes,
                SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS failures,
                AVG(duration_ms)                            AS avg_duration_ms,
                MAX(started_at)                             AS last_run
        FROM    observability.runs
        WHERE   started_at >= DATEADD(hour, -24, SYSUTCDATETIME())
        GROUP BY tool_name, app_env
    ');
END;
GO
