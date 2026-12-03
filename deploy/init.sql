-- Schema for P41. The API applies the same statements at startup (CREATE ... IF NOT EXISTS), so this file is
-- only needed when you want the schema before the first request. Mounted read-only by compose.yaml.
CREATE TABLE IF NOT EXISTS runs_v1 (
  id uuid PRIMARY KEY,
  tenant_id varchar(80) NOT NULL,
  caller_id varchar(80) NOT NULL,
  role varchar(16) NOT NULL CHECK (role IN ('reader','operator','steward')),
  purpose varchar(200) NOT NULL,
  scenario varchar(64) NOT NULL,
  task_preview varchar(120) NOT NULL,
  task_sha256 char(64) NOT NULL,
  status varchar(16) NOT NULL CHECK (status IN ('running','completed','failed')),
  termination_reason varchar(32),
  error_code varchar(64),
  error_message varchar(300),
  answer varchar(1000),
  evidence jsonb NOT NULL DEFAULT '[]',
  limits jsonb NOT NULL,
  usage jsonb NOT NULL DEFAULT '{}',
  estimated_cost_usd double precision NOT NULL DEFAULT 0,
  idempotency_key varchar(128),
  fingerprint char(64),
  correlation_id varchar(64) NOT NULL,
  trace_id char(32) NOT NULL,
  created_at timestamptz NOT NULL,
  finished_at timestamptz,
  CONSTRAINT uq_run_idempotency UNIQUE (tenant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS runs_tenant_created_idx ON runs_v1 (tenant_id, created_at DESC);
CREATE TABLE IF NOT EXISTS run_spans_v1 (
  run_id uuid NOT NULL REFERENCES runs_v1(id) ON DELETE CASCADE,
  span_id char(16) NOT NULL,
  parent_span_id char(16),
  seq integer NOT NULL,
  name varchar(120) NOT NULL,
  component varchar(16) NOT NULL,
  outcome varchar(16) NOT NULL,
  depth integer NOT NULL CHECK (depth >= 0),
  offset_ms double precision NOT NULL CHECK (offset_ms >= 0),
  duration_ms double precision NOT NULL CHECK (duration_ms >= 0),
  attributes jsonb NOT NULL DEFAULT '{}',
  PRIMARY KEY (run_id, span_id)
);
CREATE TABLE IF NOT EXISTS run_audit_v1 (
  id bigserial PRIMARY KEY,
  run_id uuid NOT NULL REFERENCES runs_v1(id) ON DELETE CASCADE,
  seq integer NOT NULL,
  action varchar(64) NOT NULL,
  actor varchar(80) NOT NULL,
  resource varchar(120) NOT NULL,
  policy_version varchar(40) NOT NULL,
  outcome varchar(16) NOT NULL,
  created_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS side_effects_v1 (
  tenant_id varchar(80) NOT NULL,
  idempotency_key varchar(128) NOT NULL,
  tool varchar(64) NOT NULL,
  result jsonb NOT NULL,
  created_at timestamptz NOT NULL,
  PRIMARY KEY (tenant_id, idempotency_key, tool)
);
