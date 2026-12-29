-- Same 17 tables, site_domain columns, composite PKs, and indexes as search_silo/store.py, for PostgreSQL / Cloud SQL.
CREATE TABLE IF NOT EXISTS keywords (
  keyword TEXT NOT NULL,
  country TEXT NOT NULL DEFAULT 'gb',
  source TEXT NOT NULL,
  added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  site_domain TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (keyword, country, site_domain));

CREATE TABLE IF NOT EXISTS serp_snapshots (
  id BIGSERIAL PRIMARY KEY,
  keyword TEXT NOT NULL,
  country TEXT NOT NULL,
  engine TEXT NOT NULL,
  provider TEXT NOT NULL,
  status TEXT NOT NULL,
  detail TEXT,
  extras_json JSONB,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  site_domain TEXT NOT NULL DEFAULT '');

CREATE TABLE IF NOT EXISTS serp_results (
  snapshot_id BIGINT NOT NULL REFERENCES serp_snapshots(id),
  position INT NOT NULL,
  url TEXT NOT NULL,
  domain TEXT NOT NULL,
  title TEXT,
  snippet TEXT,
  PRIMARY KEY (snapshot_id, position));
CREATE INDEX IF NOT EXISTS ix_serp_results_domain ON serp_results(domain);

CREATE TABLE IF NOT EXISTS page_audits (
  id BIGSERIAL PRIMARY KEY,
  url TEXT NOT NULL,
  domain TEXT NOT NULL,
  status TEXT NOT NULL,
  status_code INT,
  word_count INT,
  title_length INT,
  meta_description_length INT,
  h2_count INT,
  h3_count INT,
  images INT,
  images_missing_alt INT,
  internal_links INT,
  external_links INT,
  tables INT,
  lists INT,
  videos INT,
  has_author INT,
  has_open_graph INT,
  schema_types_json JSONB,
  date_published TEXT,
  date_modified TEXT,
  data_json JSONB NOT NULL,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_page_audits_url ON page_audits(url);

CREATE TABLE IF NOT EXISTS page_speed (
  id BIGSERIAL PRIMARY KEY,
  url TEXT NOT NULL,
  strategy TEXT NOT NULL,
  lab_performance_score INT,
  field_data_available INT,
  field_p75_json JSONB,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS domain_metrics (
  domain TEXT NOT NULL,
  source TEXT NOT NULL,
  metric TEXT NOT NULL,
  value DOUBLE PRECISION,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (domain, source, metric, fetched_at));

CREATE TABLE IF NOT EXISTS owned_metrics (
  id BIGSERIAL PRIMARY KEY,
  site TEXT NOT NULL,
  source TEXT NOT NULL,
  start_date TEXT,
  end_date TEXT,
  query TEXT,
  page TEXT,
  date TEXT,
  clicks DOUBLE PRECISION,
  impressions DOUBLE PRECISION,
  ctr DOUBLE PRECISION,
  position DOUBLE PRECISION,
  pulled_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  site_domain TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS ix_owned_metrics ON owned_metrics(site, source, query);

CREATE TABLE IF NOT EXISTS keyword_volumes (
  keyword TEXT NOT NULL,
  country TEXT NOT NULL,
  source TEXT NOT NULL,
  avg_monthly_searches INT,
  competition TEXT,
  cpc DOUBLE PRECISION,
  monthly_json JSONB,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  site_domain TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (keyword, country, source, site_domain));

CREATE TABLE IF NOT EXISTS serp_features (
  id BIGSERIAL PRIMARY KEY,
  keyword TEXT NOT NULL,
  country TEXT NOT NULL,
  ai_overview_present INT,
  own_cited_in_ai_overview INT,
  featured_snippet_domain TEXT,
  organic_own_position INT,
  data_json JSONB NOT NULL,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  site_domain TEXT NOT NULL DEFAULT '');

CREATE TABLE IF NOT EXISTS ai_answers (
  id BIGSERIAL PRIMARY KEY,
  query TEXT NOT NULL,
  engine TEXT NOT NULL,
  provider TEXT NOT NULL,
  status TEXT NOT NULL,
  answer TEXT,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  site_domain TEXT NOT NULL DEFAULT '');

CREATE TABLE IF NOT EXISTS ai_citations (
  answer_id BIGINT NOT NULL REFERENCES ai_answers(id),
  position INT NOT NULL,
  url TEXT NOT NULL,
  domain TEXT NOT NULL,
  is_own INT NOT NULL,
  PRIMARY KEY (answer_id, position));
CREATE INDEX IF NOT EXISTS ix_ai_citations_domain ON ai_citations(domain);

CREATE TABLE IF NOT EXISTS job_runs (
  id BIGSERIAL PRIMARY KEY,
  site_domain TEXT NOT NULL DEFAULT '',
  steps_json TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'queued',
  detail TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ);
CREATE INDEX IF NOT EXISTS ix_job_runs_status ON job_runs(status, site_domain);

CREATE TABLE IF NOT EXISTS site_silo_maps (
  id BIGSERIAL PRIMARY KEY,
  site_domain TEXT NOT NULL,
  brand_name TEXT,
  country TEXT NOT NULL DEFAULT 'gb',
  schema_version TEXT NOT NULL,
  services_json JSONB NOT NULL,
  silo_map_json JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_site_silo_maps_domain ON site_silo_maps(site_domain, created_at);

CREATE TABLE IF NOT EXISTS site_content_briefs (
  id BIGSERIAL PRIMARY KEY,
  site_domain TEXT NOT NULL,
  keyword TEXT NOT NULL,
  country TEXT NOT NULL DEFAULT 'gb',
  slug TEXT NOT NULL,
  brief_json JSONB NOT NULL,
  geo_2027_json JSONB NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_site_content_briefs_lookup ON site_content_briefs(site_domain, keyword, country);

CREATE TABLE IF NOT EXISTS cloud_credentials (
  section TEXT NOT NULL,
  name TEXT NOT NULL,
  cipher_text TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (section, name));

CREATE TABLE IF NOT EXISTS site_api_budgets (
  site_domain TEXT NOT NULL,
  provider TEXT NOT NULL,
  day_utc TEXT NOT NULL,
  calls_used INT NOT NULL DEFAULT 0,
  daily_cap INT NOT NULL DEFAULT 500,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (site_domain, provider, day_utc));

CREATE TABLE IF NOT EXISTS site_generated_pages (
  id BIGSERIAL PRIMARY KEY,
  site_domain TEXT NOT NULL,
  slug TEXT NOT NULL,
  keyword TEXT NOT NULL,
  title TEXT NOT NULL,
  markdown_body TEXT NOT NULL,
  jsonld_json JSONB NOT NULL,
  flow_id TEXT,
  langfuse_trace_id TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ix_site_generated_pages_domain ON site_generated_pages(site_domain, slug);

-- Idempotent migration for pre-existing databases lacking site_domain or job_runs columns:
ALTER TABLE keywords ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT '';
ALTER TABLE serp_snapshots ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT '';
ALTER TABLE serp_features ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT '';
ALTER TABLE ai_answers ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT '';
ALTER TABLE owned_metrics ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT '';
ALTER TABLE keyword_volumes ADD COLUMN IF NOT EXISTS site_domain TEXT NOT NULL DEFAULT '';
ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS steps_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
ALTER TABLE job_runs ADD COLUMN IF NOT EXISTS finished_at TIMESTAMPTZ;

-- Upgrade legacy primary keys on keywords and keyword_volumes to include site_domain:
DO $$
DECLARE
  con_name TEXT;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_index i
    JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
    WHERE i.indrelid = 'keywords'::regclass AND i.indisprimary AND a.attname = 'site_domain'
  ) THEN
    SELECT conname INTO con_name FROM pg_constraint WHERE conrelid = 'keywords'::regclass AND contype = 'p';
    IF con_name IS NOT NULL THEN
      EXECUTE format('ALTER TABLE keywords DROP CONSTRAINT IF EXISTS %I', con_name);
    END IF;
    ALTER TABLE keywords ADD PRIMARY KEY (keyword, country, site_domain);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_index i
    JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
    WHERE i.indrelid = 'keyword_volumes'::regclass AND i.indisprimary AND a.attname = 'site_domain'
  ) THEN
    SELECT conname INTO con_name FROM pg_constraint WHERE conrelid = 'keyword_volumes'::regclass AND contype = 'p';
    IF con_name IS NOT NULL THEN
      EXECUTE format('ALTER TABLE keyword_volumes DROP CONSTRAINT IF EXISTS %I', con_name);
    END IF;
    ALTER TABLE keyword_volumes ADD PRIMARY KEY (keyword, country, source, site_domain);
  END IF;
END $$;

-- Site-partitioned tenant indexes (matching _SITE_INDEXES in search_silo/store.py):
CREATE INDEX IF NOT EXISTS ix_keywords_site ON keywords(site_domain, country);
CREATE INDEX IF NOT EXISTS ix_serp_snapshots_site ON serp_snapshots(site_domain, keyword, country, engine);
CREATE INDEX IF NOT EXISTS ix_serp_features_site ON serp_features(site_domain, keyword, country);
CREATE INDEX IF NOT EXISTS ix_ai_answers_site ON ai_answers(site_domain, query, engine);
CREATE INDEX IF NOT EXISTS ix_owned_metrics_site ON owned_metrics(site_domain, site, source);
CREATE INDEX IF NOT EXISTS ix_keyword_volumes_site ON keyword_volumes(site_domain, country, keyword);
