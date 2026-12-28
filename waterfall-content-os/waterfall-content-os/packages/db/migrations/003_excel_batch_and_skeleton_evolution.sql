-- Migration 003: Excel Batch Intake, Per-Row Site-DNA Adaptations, and Skeleton Evolution Ledger
-- Additive, non-destructive, idempotent DDL compatible with schema.sql and 002_enterprise_v2_schema.sql.
-- Subject-independent: supports any website, vertical, content archetype, and 235-column left-to-right waterfall run.

BEGIN;

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------------------
-- 1. excel_upload_batches: batch-level metadata for .xlsx/.csv/JSON uploads
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS excel_upload_batches (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  batch_key VARCHAR(120) UNIQUE NOT NULL,
  source_filename VARCHAR(255),
  source_format VARCHAR(16) NOT NULL DEFAULT 'xlsx'
    CHECK (source_format IN ('xlsx', 'csv', 'json')),
  upload_mode VARCHAR(32) NOT NULL DEFAULT 'single_col_a'
    CHECK (upload_mode IN ('single_col_a', 'multi_col_ag', 'mixed')),
  total_rows INTEGER NOT NULL DEFAULT 0 CHECK (total_rows >= 0),
  completed_rows INTEGER NOT NULL DEFAULT 0 CHECK (completed_rows >= 0),
  failed_rows INTEGER NOT NULL DEFAULT 0 CHECK (failed_rows >= 0),
  active_column_count INTEGER NOT NULL DEFAULT 235 CHECK (active_column_count >= 1),
  status VARCHAR(24) NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued', 'running', 'completed', 'partial', 'failed')),
  exported_xlsx_gcs_uri TEXT,
  exported_csv_gcs_uri TEXT,
  defer_media BOOLEAN NOT NULL DEFAULT FALSE,
  media_status TEXT NOT NULL DEFAULT 'INLINE_WITH_PIPELINE',
  batch_metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  tenant_id UUID NOT NULL DEFAULT '00000000-0000-0000-0000-000000000000',
  created_by VARCHAR(255),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_excel_upload_batches_status
  ON excel_upload_batches(status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_excel_upload_batches_tenant
  ON excel_upload_batches(tenant_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- 2. excel_upload_rows: per-row intake payload, execution telemetry, and score
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS excel_upload_rows (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  batch_id UUID NOT NULL REFERENCES excel_upload_batches(id) ON DELETE CASCADE,
  row_index INTEGER NOT NULL CHECK (row_index >= 1),
  job_id UUID REFERENCES jobs(id) ON DELETE SET NULL,
  excel_base_brief JSONB NOT NULL DEFAULT '{}'::jsonb,
  overall_site_description TEXT NOT NULL DEFAULT '',
  content_type_profile VARCHAR(64) NOT NULL
    CHECK (content_type_profile IN (
      'landing_page_sales',
      'main_service_page',
      'informational_blog',
      'technical_deep_dive'
    )),
  main_keyword VARCHAR(255) NOT NULL,
  page_topics_and_outcome JSONB NOT NULL DEFAULT '{}'::jsonb,
  target_market VARCHAR(255) NOT NULL DEFAULT 'Global',
  site_base_url TEXT,
  langfuse_trace_id VARCHAR(128),
  masterpiece_score DECIMAL(5,2)
    CHECK (masterpiece_score IS NULL OR (masterpiece_score >= 0 AND masterpiece_score <= 100)),
  masterpiece_tier VARCHAR(32),
  validation_status VARCHAR(24) NOT NULL DEFAULT 'pending'
    CHECK (validation_status IN ('pending', 'pass', 'fail', 'hard_fail')),
  status VARCHAR(24) NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued', 'running', 'completed', 'partial', 'failed')),
  exported_columns_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  defer_media BOOLEAN NOT NULL DEFAULT FALSE,
  media_status TEXT NOT NULL DEFAULT 'INLINE_WITH_PIPELINE',
  error_message TEXT,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at TIMESTAMP,
  UNIQUE(batch_id, row_index)
);

CREATE INDEX IF NOT EXISTS idx_excel_upload_rows_batch_status
  ON excel_upload_rows(batch_id, status);

CREATE INDEX IF NOT EXISTS idx_excel_upload_rows_content_type
  ON excel_upload_rows(content_type_profile, status);

CREATE INDEX IF NOT EXISTS idx_excel_upload_rows_langfuse_trace
  ON excel_upload_rows(langfuse_trace_id)
  WHERE langfuse_trace_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_excel_upload_rows_base_brief_gin
  ON excel_upload_rows USING GIN (excel_base_brief);

-- ---------------------------------------------------------------------------
-- 3. row_site_dna_adaptations: L1-905 Site-DNA inference and per-(row,col) routing
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS row_site_dna_adaptations (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  row_id UUID NOT NULL REFERENCES excel_upload_rows(id) ON DELETE CASCADE,
  batch_id UUID NOT NULL REFERENCES excel_upload_batches(id) ON DELETE CASCADE,
  source_field_id VARCHAR(32) NOT NULL DEFAULT 'L1-905',
  site_dna_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  inferred_vertical VARCHAR(100) NOT NULL,
  audience_register VARCHAR(100),
  adapted_system_directives JSONB NOT NULL DEFAULT '{}'::jsonb,
  adapted_prompt_directives JSONB NOT NULL DEFAULT '{}'::jsonb,
  column_routing_overrides JSONB NOT NULL DEFAULT '{}'::jsonb,
  compliance_guardrails TEXT[] NOT NULL DEFAULT '{}',
  visual_aesthetic_seed JSONB NOT NULL DEFAULT '{}'::jsonb,
  model_used VARCHAR(64),
  langfuse_observation_id VARCHAR(128),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(row_id)
);

CREATE INDEX IF NOT EXISTS idx_row_site_dna_batch
  ON row_site_dna_adaptations(batch_id);

CREATE INDEX IF NOT EXISTS idx_row_site_dna_vertical
  ON row_site_dna_adaptations(inferred_vertical);

CREATE INDEX IF NOT EXISTS idx_row_site_dna_overrides_gin
  ON row_site_dna_adaptations USING GIN (column_routing_overrides);

CREATE INDEX IF NOT EXISTS idx_row_site_dna_payload_gin
  ON row_site_dna_adaptations USING GIN (site_dna_json);

-- ---------------------------------------------------------------------------
-- 4. skeleton_evolution_ledger: Langfuse-driven skeleton evolution & 5-agent QA
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS skeleton_evolution_ledger (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  evolution_key VARCHAR(120) UNIQUE NOT NULL,
  field_id VARCHAR(100) NOT NULL,
  content_type_profile VARCHAR(64),
  inferred_vertical VARCHAR(100),
  previous_version_hash VARCHAR(64),
  new_version_hash VARCHAR(64),
  trigger_source VARCHAR(64) NOT NULL DEFAULT 'langfuse_telemetry'
    CHECK (trigger_source IN (
      'langfuse_telemetry',
      '5agent_prompt_approval',
      'manual_audit',
      'scheduled_optimization'
    )),
  langfuse_trace_ids TEXT[] NOT NULL DEFAULT '{}',
  observed_metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  system_instruction_diff_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  dynamic_prompt_diff_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  approval_composite_score DECIMAL(5,2)
    CHECK (approval_composite_score IS NULL OR (approval_composite_score >= 0 AND approval_composite_score <= 100)),
  agent_approval_scores_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  approval_status VARCHAR(24) NOT NULL DEFAULT 'pending'
    CHECK (approval_status IN ('pending', 'approved', 'rejected', 'applied', 'rolled_back')),
  preserved_slots TEXT[] NOT NULL DEFAULT '{}',
  slot_preservation_verified BOOLEAN NOT NULL DEFAULT false,
  subject_leakage_checked BOOLEAN NOT NULL DEFAULT false,
  subject_leakage_detected BOOLEAN NOT NULL DEFAULT false,
  applied_at TIMESTAMP,
  created_by VARCHAR(255),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_skeleton_evolution_field
  ON skeleton_evolution_ledger(field_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_skeleton_evolution_status
  ON skeleton_evolution_ledger(approval_status, slot_preservation_verified);

CREATE INDEX IF NOT EXISTS idx_skeleton_evolution_vertical
  ON skeleton_evolution_ledger(inferred_vertical, content_type_profile);

CREATE INDEX IF NOT EXISTS idx_skeleton_evolution_scores_gin
  ON skeleton_evolution_ledger USING GIN (agent_approval_scores_json);

COMMIT;
