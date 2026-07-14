-- xHawk 开发/测试执行追踪表。
-- telemetry 数据不参与 NebulaGraph 在线业务事实查询。

CREATE SCHEMA IF NOT EXISTS telemetry;

CREATE TABLE IF NOT EXISTS telemetry.trace_runs (
    trace_id VARCHAR(128) PRIMARY KEY,
    dify_workflow_run_id VARCHAR(128),
    tenant_id VARCHAR(64) NOT NULL,
    user_query TEXT NOT NULL DEFAULT '',
    status VARCHAR(32) NOT NULL DEFAULT 'RUNNING',
    intent VARCHAR(128),
    summary JSONB NOT NULL DEFAULT '{}',
    attributes JSONB NOT NULL DEFAULT '{}',
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,
    duration_ms INT,
    event_count INT NOT NULL DEFAULT 0,
    has_truncated_payload BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_trace_runs_started_at ON telemetry.trace_runs(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_trace_runs_status ON telemetry.trace_runs(status);
CREATE INDEX IF NOT EXISTS idx_trace_runs_tenant ON telemetry.trace_runs(tenant_id);
CREATE INDEX IF NOT EXISTS idx_trace_runs_dify_run ON telemetry.trace_runs(dify_workflow_run_id);

CREATE TABLE IF NOT EXISTS telemetry.trace_events (
    event_id VARCHAR(128) PRIMARY KEY,
    trace_id VARCHAR(128) NOT NULL REFERENCES telemetry.trace_runs(trace_id) ON DELETE CASCADE,
    client_event_id VARCHAR(160) NOT NULL,
    parent_event_id VARCHAR(128),
    sequence INT NOT NULL,
    source VARCHAR(32) NOT NULL,
    stage VARCHAR(32) NOT NULL,
    event_type VARCHAR(96) NOT NULL,
    name VARCHAR(256) NOT NULL,
    status VARCHAR(16) NOT NULL,
    input JSONB NOT NULL DEFAULT '{}',
    output JSONB NOT NULL DEFAULT '{}',
    evidence_refs JSONB NOT NULL DEFAULT '[]',
    error JSONB,
    attributes JSONB NOT NULL DEFAULT '{}',
    occurred_at TIMESTAMPTZ NOT NULL,
    duration_ms INT,
    is_truncated BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT uq_trace_event_client_id UNIQUE(trace_id, client_event_id)
);

CREATE INDEX IF NOT EXISTS idx_trace_events_trace_sequence ON telemetry.trace_events(trace_id, sequence);
CREATE INDEX IF NOT EXISTS idx_trace_events_stage_status ON telemetry.trace_events(stage, status);
