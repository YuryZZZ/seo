CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE OR REPLACE FUNCTION trigger_set_version_hash()
RETURNS TRIGGER AS $$
BEGIN
  NEW.version_hash = encode(digest(
    concat(coalesce(NEW.field_id,''), coalesce(NEW.si_objective,''), coalesce(NEW.dp_template,''), coalesce(NEW.model_id,''), coalesce(NEW.updated_at::text,'')),
    'sha256'
  ), 'hex');
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TABLE IF NOT EXISTS provider_registry (
  id VARCHAR(50) PRIMARY KEY,
  display_name VARCHAR(100) NOT NULL,
  api_base_url TEXT,
  auth_type VARCHAR(20) CHECK (auth_type IN ('bearer', 'api_key', 'oauth2')),
  is_active BOOLEAN DEFAULT true,
  rate_limit_rpm INTEGER DEFAULT 60,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS model_registry (
  id VARCHAR(50) PRIMARY KEY,
  provider_id VARCHAR(50) REFERENCES provider_registry(id),
  display_name VARCHAR(100),
  modality VARCHAR(20) CHECK (modality IN ('text', 'image', 'video', 'audio', 'data')),
  context_window INTEGER,
  max_output_tokens INTEGER,
  is_deprecated BOOLEAN DEFAULT false,
  eol_date DATE,
  is_allowed BOOLEAN DEFAULT true,
  cost_per_1k_input DECIMAL(10,6) DEFAULT 0,
  cost_per_1k_output DECIMAL(10,6) DEFAULT 0,
  capabilities JSONB DEFAULT '{}',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS validation_rules_registry (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  rule_id VARCHAR(100) UNIQUE,
  rule_name VARCHAR(100) NOT NULL,
  rule_type VARCHAR(50) CHECK (rule_type IN (
    'word_count_min', 'word_count_range', 'max_length', 
    'regex_match', 'json_valid', 'list_min_len', 
    'forbidden_terms_absent', 'llm_judge_factual', 'custom', 'required_contains'
  )),
  rule_config_json JSONB NOT NULL DEFAULT '{}',
  severity VARCHAR(20) DEFAULT 'error' CHECK (severity IN ('hard_fail', 'error', 'warning', 'info')),
  error_message VARCHAR(255),
  is_active BOOLEAN DEFAULT true,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS field_library (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  field_id VARCHAR(100) NOT NULL,
  version_hash VARCHAR(64),
  valid_from TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  valid_to TIMESTAMP,
  field_name VARCHAR(200),
  section VARCHAR(50),
  field_mode VARCHAR(20) CHECK (field_mode IN ('input', 'research', 'derived', 'generated', 'media', 'validation', 'audit', 'content')),
  waterfall_level INTEGER NOT NULL,
  depends_on TEXT[] DEFAULT '{}',
  outputs_to TEXT[] DEFAULT '{}',
  si_objective TEXT NOT NULL,
  si_must_do TEXT[] DEFAULT '{}',
  si_must_not_do TEXT[] DEFAULT '{}',
  si_decision_rules JSONB DEFAULT '{}',
  si_quality_requirements TEXT[] DEFAULT '{}',
  si_failure_conditions TEXT[] DEFAULT '{}',
  dp_template TEXT NOT NULL,
  dp_required_vars TEXT[] DEFAULT '{}',
  dp_optional_vars TEXT[] DEFAULT '{}',
  dp_empty_value_behavior VARCHAR(20) DEFAULT 'fail' CHECK (dp_empty_value_behavior IN ('fail', 'skip', 'default')),
  provider_id VARCHAR(50) REFERENCES provider_registry(id),
  model_id VARCHAR(50) REFERENCES model_registry(id),
  modality VARCHAR(20) DEFAULT 'text',
  temperature DECIMAL(3,2) DEFAULT 0.7 CHECK (temperature >= 0 AND temperature <= 2),
  max_tokens INTEGER DEFAULT 2000,
  top_p DECIMAL(3,2) DEFAULT 1.0,
  retry_limit INTEGER DEFAULT 3,
  execution_policy VARCHAR(50) DEFAULT 'run_once',
  timeout_seconds INTEGER DEFAULT 60,
  validation_rule_ids TEXT[] DEFAULT '{}',
  hard_fail_rule_ids TEXT[] DEFAULT '{}',
  output_type VARCHAR(20) CHECK (output_type IN ('string', 'json', 'list', 'url', 'binary', 'html', 'markdown', 'text')),
  json_schema JSONB,
  media_profile_id UUID,
  is_active BOOLEAN DEFAULT true,
  created_by VARCHAR(255),
  notes TEXT,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(field_id, valid_from)
);

CREATE INDEX IF NOT EXISTS idx_field_library_current ON field_library(field_id) WHERE valid_to IS NULL;
CREATE INDEX IF NOT EXISTS idx_field_library_level ON field_library(waterfall_level, valid_to) WHERE valid_to IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_field_library_current_field_id ON field_library(field_id) WHERE valid_to IS NULL;

DROP TRIGGER IF EXISTS set_version_hash ON field_library;
CREATE TRIGGER set_version_hash
  BEFORE INSERT OR UPDATE ON field_library
  FOR EACH ROW
  EXECUTE FUNCTION trigger_set_version_hash();

CREATE TABLE IF NOT EXISTS media_image_profiles (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  profile_name VARCHAR(100) NOT NULL,
  model_id VARCHAR(50) REFERENCES model_registry(id),
  size VARCHAR(20) DEFAULT '1024x1024',
  quality VARCHAR(20) DEFAULT 'high',
  output_format VARCHAR(10) DEFAULT 'webp' CHECK (output_format IN ('png', 'jpeg', 'webp')),
  output_compression INTEGER CHECK (output_compression BETWEEN 0 AND 100),
  background VARCHAR(20) DEFAULT 'auto' CHECK (background IN ('transparent', 'opaque', 'auto')),
  subject_template TEXT,
  scenario TEXT,
  composition_rules TEXT[] DEFAULT '{}',
  camera_specs TEXT[] DEFAULT '{}',
  style_preset VARCHAR(50),
  negative_prompt TEXT[] DEFAULT '{}',
  constraints TEXT[] DEFAULT '{}',
  is_active BOOLEAN DEFAULT true
);

CREATE TABLE IF NOT EXISTS media_video_profiles (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  profile_name VARCHAR(100) NOT NULL,
  model_id VARCHAR(50) REFERENCES model_registry(id),
  duration_seconds INTEGER CHECK (duration_seconds IN (4, 8, 12)),
  aspect_ratio VARCHAR(10) DEFAULT '16:9',
  resolution VARCHAR(20) DEFAULT '1080p',
  prompt_template TEXT,
  input_reference_image_url TEXT,
  cinematic_rules JSONB DEFAULT '{}',
  webhook_url TEXT,
  poll_interval_seconds INTEGER DEFAULT 30,
  is_active BOOLEAN DEFAULT true
);

CREATE TABLE IF NOT EXISTS content_type_templates (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  template_key VARCHAR(100) UNIQUE NOT NULL,
  template_name VARCHAR(200) NOT NULL,
  description TEXT,
  entity_type VARCHAR(100),
  default_runtime_context JSONB DEFAULT '{}',
  default_field_ids TEXT[] DEFAULT '{}',
  compile_config_json JSONB DEFAULT '{}',
  is_active BOOLEAN DEFAULT true,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS jobs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  thread_id VARCHAR(255) UNIQUE NOT NULL,
  content_type VARCHAR(50),
  entity VARCHAR(255),
  location VARCHAR(255),
  service VARCHAR(255),
  field_library_version_hash VARCHAR(64),
  status VARCHAR(20) DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'paused', 'completed', 'failed')),
  input_payload_json JSONB DEFAULT '{}',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  tenant_id UUID DEFAULT '00000000-0000-0000-0000-000000000000'
);

CREATE TABLE IF NOT EXISTS field_values (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  job_id UUID REFERENCES jobs(id) ON DELETE CASCADE,
  field_id VARCHAR(100) NOT NULL,
  attempt_count INTEGER DEFAULT 1,
  value_text TEXT,
  value_json JSONB,
  value_binary BYTEA,
  output_type VARCHAR(20),
  model_used VARCHAR(50),
  tokens_input INTEGER,
  tokens_output INTEGER,
  cost_usd DECIMAL(10,6),
  latency_ms INTEGER,
  started_at TIMESTAMP,
  completed_at TIMESTAMP,
  validation_status VARCHAR(20),
  validation_errors JSONB DEFAULT '[]',
  checkpoint_id VARCHAR(255),
  UNIQUE(job_id, field_id, attempt_count)
);

CREATE INDEX IF NOT EXISTS idx_field_values_job ON field_values(job_id);

CREATE TABLE IF NOT EXISTS runtime_context (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  job_id UUID REFERENCES jobs(id) ON DELETE CASCADE,
  context_key VARCHAR(100) NOT NULL,
  context_value JSONB,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(job_id, context_key)
);

CREATE TABLE IF NOT EXISTS media_generation_jobs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  field_value_id UUID REFERENCES field_values(id),
  provider VARCHAR(50),
  external_job_id VARCHAR(255),
  status VARCHAR(20) DEFAULT 'queued' CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
  requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  completed_at TIMESTAMP,
  asset_url TEXT,
  metadata JSONB DEFAULT '{}',
  next_poll_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  retry_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS experiments (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  experiment_name VARCHAR(200) NOT NULL,
  base_field_id VARCHAR(100) NOT NULL,
  base_target_type VARCHAR(30) DEFAULT 'field' CHECK (base_target_type IN ('field', 'execution_group')),
  base_target_id VARCHAR(100),
  status VARCHAR(20) DEFAULT 'draft' CHECK (status IN ('draft', 'running', 'completed', 'archived')),
  dataset_id UUID,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS experiment_variants (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  experiment_id UUID REFERENCES experiments(id) ON DELETE CASCADE,
  variant_name VARCHAR(50) NOT NULL,
  si_objective TEXT,
  dp_template TEXT,
  model_id VARCHAR(50),
  temperature DECIMAL(3,2),
  max_tokens INTEGER,
  validation_rule_ids TEXT[] DEFAULT '{}',
  hard_fail_rule_ids TEXT[] DEFAULT '{}',
  runs_count INTEGER DEFAULT 0,
  avg_score DECIMAL(5,2),
  total_cost DECIMAL(10,2) DEFAULT 0,
  is_winner BOOLEAN DEFAULT false,
  UNIQUE(experiment_id, variant_name)
);

CREATE TABLE IF NOT EXISTS experiment_runs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  experiment_id UUID REFERENCES experiments(id) ON DELETE CASCADE,
  variant_id UUID REFERENCES experiment_variants(id) ON DELETE CASCADE,
  job_id UUID REFERENCES jobs(id) ON DELETE SET NULL,
  input_payload_json JSONB DEFAULT '{}',
  output_value_json JSONB DEFAULT '{}',
  validation_summary_json JSONB DEFAULT '{}',
  judge_score DECIMAL(6,2),
  latency_ms INTEGER,
  cost_usd DECIMAL(10,6) DEFAULT 0,
  status VARCHAR(20) DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed')),
  error_message TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  completed_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_experiment_runs_experiment ON experiment_runs(experiment_id, status);

CREATE TABLE IF NOT EXISTS compiled_artifacts (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  artifact_type VARCHAR(50) NOT NULL CHECK (artifact_type IN ('field_manifest', 'graph', 'content_template_manifest', 'experiment_report')),
  content_type_template_id UUID REFERENCES content_type_templates(id) ON DELETE SET NULL,
  field_library_version_hash VARCHAR(64),
  compile_input_json JSONB DEFAULT '{}',
  artifact_json JSONB NOT NULL DEFAULT '{}',
  artifact_hash VARCHAR(64),
  created_by VARCHAR(255),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_compiled_artifacts_type ON compiled_artifacts(artifact_type, created_at DESC);

CREATE TABLE IF NOT EXISTS job_events (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  job_id UUID REFERENCES jobs(id) ON DELETE CASCADE,
  event_type VARCHAR(50) NOT NULL,
  field_id VARCHAR(100),
  message TEXT,
  metadata JSONB,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
