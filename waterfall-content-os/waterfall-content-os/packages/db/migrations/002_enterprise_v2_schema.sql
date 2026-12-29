-- Migration 002: Enterprise v2 Schema Extensions for waterfall-content-os
-- Additive, idempotent DDL compatible with packages/db/schema.sql.
-- Safe to run repeatedly on fresh or existing databases.

BEGIN;

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------------------
-- 1. model_registry: alias metadata for Enterprise v2 model routing
-- ---------------------------------------------------------------------------
ALTER TABLE model_registry
  ADD COLUMN IF NOT EXISTS alias_name VARCHAR(64);

ALTER TABLE model_registry
  ADD COLUMN IF NOT EXISTS routing_version VARCHAR(32);

CREATE INDEX IF NOT EXISTS idx_model_registry_alias_name
  ON model_registry(alias_name)
  WHERE alias_name IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 2. model_routing_aliases: canonical 1:1 alias -> primary/fallback routing
--    (supports multiple aliases sharing a model, e.g. fast_extractor & validator_judge)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS model_routing_aliases (
  alias_name VARCHAR(64) PRIMARY KEY,
  primary_model_id VARCHAR(50) NOT NULL REFERENCES model_registry(id),
  fallback_model_id VARCHAR(50) REFERENCES model_registry(id),
  routing_version VARCHAR(32) NOT NULL DEFAULT '2026.12',
  purpose TEXT,
  default_config_json JSONB NOT NULL DEFAULT '{}',
  thinking_config JSONB NOT NULL DEFAULT '{"enabled":false,"budget_tokens":0,"reasoning_effort":"none"}'::jsonb,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE model_routing_aliases
  ADD COLUMN IF NOT EXISTS thinking_config JSONB NOT NULL DEFAULT '{"enabled":false,"budget_tokens":0,"reasoning_effort":"none"}'::jsonb;

CREATE INDEX IF NOT EXISTS idx_model_routing_aliases_primary
  ON model_routing_aliases(primary_model_id);

CREATE INDEX IF NOT EXISTS idx_model_routing_aliases_fallback
  ON model_routing_aliases(fallback_model_id)
  WHERE fallback_model_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 3. field_library: Enterprise v2 columns, constraints, and indexes
-- ---------------------------------------------------------------------------
ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS content_types TEXT[] DEFAULT '{}';

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS deprecation_note TEXT;

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS model_alias VARCHAR(64);

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS thinking_config JSONB NOT NULL DEFAULT '{"enabled":false,"budget_tokens":0,"reasoning_effort":"none"}'::jsonb;

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS thinking_enabled BOOLEAN NOT NULL DEFAULT false;

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS thinking_budget_tokens INTEGER NOT NULL DEFAULT 0 CHECK (thinking_budget_tokens >= 0);

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS reasoning_effort VARCHAR(20) NOT NULL DEFAULT 'none'
  CHECK (reasoning_effort IN ('none', 'low', 'medium', 'high'));

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS langfuse_config JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS council_deliberation_config JSONB NOT NULL DEFAULT '{"enabled":false,"mode":"single_model"}'::jsonb;

ALTER TABLE field_library
  ADD COLUMN IF NOT EXISTS council_deliberation_enabled BOOLEAN NOT NULL DEFAULT false;

-- Ensure field_mode CHECK constraint allows all Enterprise v2 modes idempotently.
DO $$
DECLARE
  v_conname TEXT;
BEGIN
  FOR v_conname IN
    SELECT c.conname
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE t.relname = 'field_library'
      AND n.nspname = current_schema()
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) ILIKE '%field_mode%'
  LOOP
    EXECUTE format(
      'ALTER TABLE %I.%I DROP CONSTRAINT %I',
      current_schema(),
      'field_library',
      v_conname
    );
  END LOOP;

  ALTER TABLE field_library
    ADD CONSTRAINT chk_field_library_field_mode
    CHECK (field_mode IN (
      'input', 'research', 'derived', 'generated',
      'media', 'validation', 'audit', 'content',
      'deterministic_tool'
    ));
END $$;

-- Ensure partial unique index used by idempotent current-row UPSERTs exists.
CREATE UNIQUE INDEX IF NOT EXISTS ux_field_library_current_field_id
  ON field_library(field_id)
  WHERE valid_to IS NULL;

CREATE INDEX IF NOT EXISTS idx_field_library_model_alias
  ON field_library(model_alias)
  WHERE valid_to IS NULL;

CREATE INDEX IF NOT EXISTS idx_field_library_content_types_gin
  ON field_library USING GIN (content_types)
  WHERE valid_to IS NULL;

CREATE INDEX IF NOT EXISTS idx_field_library_active_current
  ON field_library(is_active, waterfall_level)
  WHERE valid_to IS NULL;

CREATE INDEX IF NOT EXISTS idx_field_library_thinking_current
  ON field_library(thinking_enabled, reasoning_effort)
  WHERE valid_to IS NULL;

CREATE INDEX IF NOT EXISTS idx_field_library_langfuse_gin
  ON field_library USING GIN (langfuse_config)
  WHERE valid_to IS NULL;

CREATE INDEX IF NOT EXISTS idx_field_library_council_enabled
  ON field_library(council_deliberation_enabled)
  WHERE valid_to IS NULL AND council_deliberation_enabled = true;

-- ---------------------------------------------------------------------------
-- 4. content_type_templates: Enterprise v2 target word count metadata
-- ---------------------------------------------------------------------------
ALTER TABLE content_type_templates
  ADD COLUMN IF NOT EXISTS target_word_count VARCHAR(40);

-- ---------------------------------------------------------------------------
-- 5. validation_rules_registry: ensure rule_type CHECK covers Enterprise v2 rules
-- ---------------------------------------------------------------------------
DO $$
DECLARE
  v_conname TEXT;
BEGIN
  FOR v_conname IN
    SELECT c.conname
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE t.relname = 'validation_rules_registry'
      AND n.nspname = current_schema()
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) ILIKE '%rule_type%'
  LOOP
    EXECUTE format(
      'ALTER TABLE %I.%I DROP CONSTRAINT %I',
      current_schema(),
      'validation_rules_registry',
      v_conname
    );
  END LOOP;

  ALTER TABLE validation_rules_registry
    ADD CONSTRAINT chk_validation_rules_rule_type
    CHECK (rule_type IN (
      'word_count_min', 'word_count_range', 'max_length',
      'regex_match', 'json_valid', 'json_enum', 'list_min_len', 'list_len_range',
      'forbidden_terms_absent', 'llm_judge_factual',
      'custom', 'required_contains'
    ));
END $$;

COMMIT;
