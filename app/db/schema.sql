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
