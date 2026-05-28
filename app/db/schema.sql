CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS workflow_templates (
  workflow_id TEXT PRIMARY KEY,
  canonical_intent TEXT NOT NULL,
  intent_embedding vector(384),
  workflow_type TEXT NOT NULL,
  required_params JSONB NOT NULL,
  steps JSONB NOT NULL,
  tool_versions JSONB NOT NULL DEFAULT '{}',
  validation_rules JSONB NOT NULL DEFAULT '{}',
  replay_contract JSONB,
  approval_state TEXT NOT NULL DEFAULT 'active',
  approved_by TEXT,
  approved_at TIMESTAMPTZ,
  policy_version TEXT NOT NULL DEFAULT 'replay-policy-v1',
  review_notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_used_at TIMESTAMPTZ,
  success_count INTEGER NOT NULL DEFAULT 0,
  failure_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS workflow_templates_embedding_idx
ON workflow_templates USING ivfflat (intent_embedding vector_cosine_ops)
WITH (lists = 32);

ALTER TABLE workflow_templates
ADD COLUMN IF NOT EXISTS replay_contract JSONB;

ALTER TABLE workflow_templates
ADD COLUMN IF NOT EXISTS approval_state TEXT NOT NULL DEFAULT 'active';

ALTER TABLE workflow_templates
ADD COLUMN IF NOT EXISTS approved_by TEXT;

ALTER TABLE workflow_templates
ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;

ALTER TABLE workflow_templates
ADD COLUMN IF NOT EXISTS policy_version TEXT NOT NULL DEFAULT 'replay-policy-v1';

ALTER TABLE workflow_templates
ADD COLUMN IF NOT EXISTS review_notes TEXT;

CREATE TABLE IF NOT EXISTS audit_events (
  event_id BIGSERIAL PRIMARY KEY,
  request_id TEXT NOT NULL,
  workflow_id TEXT,
  event_type TEXT NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workflow_executions (
  execution_id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL,
  workflow_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  mode TEXT NOT NULL,
  status TEXT NOT NULL,
  bound_params JSONB NOT NULL DEFAULT '{}',
  result JSONB NOT NULL DEFAULT '{}',
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS run_records (
  request_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  query TEXT NOT NULL,
  user_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL DEFAULT 'demo-tenant',
  trace_id TEXT,
  workflow_id TEXT,
  mode TEXT,
  canonical_intent TEXT,
  prompt_understanding JSONB,
  replay_decision JSONB,
  request_contract JSONB,
  workflow_snapshot JSONB,
  bound_params JSONB NOT NULL DEFAULT '{}',
  partial_outputs JSONB NOT NULL DEFAULT '{}',
  result JSONB,
  quality_report JSONB,
  error JSONB,
  blocked_reason TEXT,
  failed_gates JSONB NOT NULL DEFAULT '[]',
  recovery_guidance TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS run_records_tenant_updated_idx
ON run_records(tenant_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS run_events (
  event_id BIGSERIAL PRIMARY KEY,
  request_id TEXT NOT NULL REFERENCES run_records(request_id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  event_type TEXT NOT NULL,
  data JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(request_id, sequence)
);

CREATE INDEX IF NOT EXISTS run_events_request_sequence_idx
ON run_events(request_id, sequence);
