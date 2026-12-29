from pathlib import Path
import json, textwrap
root = Path('/mnt/data/waterfall-content-os')

def write(rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip('\n'), encoding='utf-8')

# Root files
write('README.md', '''
# Waterfall Content OS

A local-first, Postgres-backed, dependency-driven content operating system for SEO/GEO content generation, experimentation, media prompt generation, and deployment to Google Cloud later.

This repository is designed so a human developer or a coding model can continue development with minimal ambiguity.

## What this repo contains

- **Admin UI**: React + AG Grid style control plane for fields, models, jobs, graphs, and experiments.
- **API**: Fastify REST API for configuration, jobs, graph inspection, and experiments.
- **Engine**: LangGraph-style waterfall executor implemented as a resilient DAG runner over `field_library.depends_on`.
- **Media worker**: Async image/video processing worker.
- **Packages**: shared validators, prompt renderer, field compiler, shared types, DB schema and seed files.
- **Infra**: Docker Compose for local development and GCP deployment manifests.

## Architecture summary

### Control plane
- `field_library`: source of truth for every field/node.
- `model_registry`: allowed models with modality and deprecation flags.
- `validation_rules_registry`: reusable validation rules.
- `content_type_templates`: optional page-type templates.
- `media_image_profiles`, `media_video_profiles`: media generation presets.

### Runtime plane
- `jobs`: workflow execution records.
- `runtime_context`: resolved values per job.
- `field_values`: all field outputs and metadata.
- `job_events`: audit log.
- `media_generation_jobs`: async media state.
- `experiments`, `experiment_variants`, `experiment_runs`: prompt/model experimentation.

## Current model assumptions

This scaffold **does not use DALL·E 2 or DALL·E 3 as active allowed models**. The seed data marks `dall-e-3` as deprecated/blocked and prefers GPT Image models. OpenAI’s current official docs list GPT Image models (`gpt-image-1.5`, `gpt-image-1`, `gpt-image-1-mini`) for image generation, and list `sora-2` / `sora-2-pro` for video generation. LangGraph JS supports `PostgresSaver` with `.setup()` for durable checkpointing. citeturn648457search2turn648457search3turn648457search0turn648457search1

## Repository structure

```text
waterfall-content-os/
├── apps/
│   ├── admin-ui/        # React + Vite UI
│   ├── api/             # Fastify API
│   ├── engine/          # Waterfall executor
│   └── media-worker/    # Async media worker
├── packages/
│   ├── db/              # SQL schema, seeds, DB helpers
│   ├── validators/      # Validation engine
│   ├── prompt-renderer/ # Nunjucks renderer
│   ├── field-compiler/  # DAG compiler/topo sort
│   └── shared-types/    # Shared TypeScript types
├── infra/
│   ├── docker/
│   └── gcp/
├── docs/
├── seeds/
└── data/
```

## Quick start

### 1. Prerequisites
- Node.js 20+
- pnpm 8+
- Docker + Docker Compose
- PostgreSQL client tools optional

### 2. Environment
Copy `.env.example` to `.env.local` and set the keys you have.

```bash
cp .env.example .env.local
```

### 3. Start locally with Docker

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

Services:
- UI: http://localhost:3000
- API: http://localhost:4000
- Postgres: localhost:5432

### 4. Seed the database

If you are not using auto-init SQL, run:

```bash
pnpm db:seed
```

### 5. Create and run a job

```bash
curl -X POST http://localhost:4000/api/jobs \
  -H 'Content-Type: application/json' \
  -d '{
    "content_type": "local_service",
    "keyword": "boiler repair",
    "location": "Kensington, London",
    "service_data_json": {"service_name":"Boiler Repair","hours":"24/7"},
    "persona_bio": "Gas Safe engineer with 15 years experience",
    "audience_profile": "Affluent homeowners"
  }'
```

Then start the engine service or call the runner manually.

## How to keep developing this repo with an LLM

Give the model these files first:
- `README.md`
- `docs/ARCHITECTURE.md`
- `docs/SERVICE_BOUNDARIES.md`
- `packages/db/schema.sql`
- `packages/db/seeds.sql`
- `packages/shared-types/src/index.ts`
- `packages/field-compiler/src/index.ts`
- `packages/validators/src/index.ts`
- `apps/engine/src/index.ts`
- `apps/api/src/index.ts`

Then ask it to continue one bounded task at a time, such as:
- "Implement PUT /api/fields/:fieldId temporal versioning"
- "Add experiment run scorecards"
- "Add AG Grid custom editor for system instructions"
- "Implement Sora webhook handling"

## Service boundaries

See `docs/SERVICE_BOUNDARIES.md`.

## UI screens

See `docs/UI_SCREENS.md`.

## DB ownership

See `docs/DB_OWNERSHIP.md`.

## Experiment workflow

See `docs/EXPERIMENT_WORKFLOW.md`.

## Local Docker setup

See `infra/docker/docker-compose.yml`.

## GCP deployment map

See `docs/GCP_DEPLOYMENT_MAP.md` and `infra/gcp/`.

## Important notes

- This repo is a **working starter implementation**, not a finished enterprise platform.
- The field library seed is intentionally small and demonstrative. Expand it with your full JSON import.
- The UI is scaffolded and operational enough for continued development, but not yet polished.
- Video generation is asynchronous by design.
''')

write('.env.example', '''
NODE_ENV=development
DATABASE_URL=postgresql://postgres:localdev@localhost:5432/waterfall_os
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
GOOGLE_API_KEY=
SERPER_API_KEY=
LANGCHAIN_API_KEY=
SITE_BASE_URL=https://example.com
API_PORT=4000
UI_PORT=3000
''')

write('package.json', '''
{
  "name": "waterfall-content-os",
  "private": true,
  "packageManager": "pnpm@8.15.7",
  "workspaces": [
    "apps/*",
    "packages/*"
  ],
  "scripts": {
    "dev": "docker compose -f infra/docker/docker-compose.yml up --build",
    "lint": "echo 'lint not configured yet'",
    "build": "pnpm -r build",
    "test": "pnpm -r test",
    "db:seed": "tsx packages/db/src/seed.ts",
    "db:init": "tsx packages/db/src/init.ts"
  },
  "devDependencies": {
    "tsx": "^4.20.3",
    "typescript": "^5.6.3"
  }
}
''')

write('pnpm-workspace.yaml', '''
packages:
  - apps/*
  - packages/*
''')

write('tsconfig.base.json', '''
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "strict": true,
    "esModuleInterop": true,
    "skipLibCheck": true,
    "forceConsistentCasingInFileNames": true,
    "resolveJsonModule": true,
    "declaration": true,
    "outDir": "dist"
  }
}
''')

# docs
write('docs/ARCHITECTURE.md', '''
# Architecture

## Control plane
Managed primarily by `apps/admin-ui` and `apps/api`.

Tables:
- provider_registry
- model_registry
- validation_rules_registry
- field_library
- content_type_templates
- media_image_profiles
- media_video_profiles

## Runtime plane
Managed primarily by `apps/engine` and `apps/media-worker`.

Tables:
- jobs
- field_values
- runtime_context
- media_generation_jobs
- job_events
- experiments
- experiment_variants
- experiment_runs

## Execution model
1. Job is created through API.
2. API seeds Level-1 runtime context.
3. Engine loads active field library.
4. Compiler topologically sorts nodes.
5. Engine executes nodes when dependencies exist in runtime context.
6. Each output is validated and persisted.
7. Media nodes may produce prompts or async generation jobs.
8. Media worker resolves async jobs and updates outputs.
''')

write('docs/SERVICE_BOUNDARIES.md', '''
# Service Boundaries

## admin-ui
Owns presentation only.
- Reads config and runtime state through API.
- Does not write to the database directly.
- Launches jobs, experiments, and edits fields through API.

## api
Owns CRUD, orchestration entry points, and governance.
- Validates writes.
- Creates jobs.
- Seeds Level-1 runtime context.
- Exposes graph view and experiment endpoints.
- Should eventually own temporal versioning for field_library.

## engine
Owns workflow execution.
- Reads field_library and runtime_context.
- Builds execution order from depends_on.
- Calls model providers.
- Runs validation.
- Persists outputs.
- Emits job_events.

## media-worker
Owns async media execution and polling.
- Processes media_asset_values or media_generation_jobs.
- Polls video jobs.
- Finalizes URLs and metadata.

## packages/db
Owns schema.sql, seeds.sql, DB helpers, and initialization scripts.

## packages/validators
Owns field-level validation logic.

## packages/field-compiler
Owns config normalization and topological sort.
''')

write('docs/UI_SCREENS.md', '''
# UI Screens

## 1. Field Library
- AG Grid spreadsheet view.
- Inline edit: field_name, section, level, model, temperature.
- Drawer/detail panel: full system instruction and dynamic prompt editing.
- Actions: save, clone, test field, create experiment variant.

## 2. Dependency Graph
- Visual node-edge graph using React Flow.
- Node types: field, model, validation rule.
- Edge types: depends_on, uses_model, validates_with.

## 3. Model Registry
- Allowed models.
- Deprecation flags.
- Modality.
- Cost metadata.

## 4. Validation Registry
- Rule definitions.
- Severity.
- JSON configs.

## 5. Jobs / Run Queue
- Current jobs.
- Status, current field, failures.
- Drill into runtime_context and field_values.

## 6. Experiment Lab
- Create variants.
- Assign dataset.
- Compare outputs and scorecards.

## 7. Media Profiles
- Image/video presets.
- Prompt presets.
- Quality and format.
''')

write('docs/DB_OWNERSHIP.md', '''
# DB Ownership by Service

## api
Read/write:
- field_library
- validation_rules_registry
- model_registry
- provider_registry
- content_type_templates
- experiments
- experiment_variants
- jobs
- runtime_context (Level-1 seeding)

## engine
Read:
- field_library
- validation_rules_registry
- model_registry
- content_type_templates
- runtime_context
Write:
- field_values
- runtime_context
- jobs
- job_events
- media_generation_jobs (if async media step is part of field execution)

## media-worker
Read:
- media_generation_jobs
- field_values
- media_image_profiles
- media_video_profiles
Write:
- media_generation_jobs
- field_values
- runtime_context (if a generated media URL should become a field dependency)

## admin-ui
No direct DB ownership. Goes through API.
''')

write('docs/EXPERIMENT_WORKFLOW.md', '''
# Experiment Workflow

1. User selects a base field.
2. UI creates an `experiments` row.
3. UI creates one or more `experiment_variants` rows with overrides.
4. API enqueues experiment runs.
5. Experiment runner executes the same input dataset for each variant.
6. Outputs are scored and stored in `experiment_runs`.
7. UI compares latency, cost, validation pass rate, and judge score.
8. Winning variant may be promoted into the active field_library row.
''')

write('docs/GCP_DEPLOYMENT_MAP.md', '''
# GCP Deployment Map

## Local to GCP mapping
- Postgres -> Cloud SQL for PostgreSQL
- api -> Cloud Run service
- admin-ui -> Cloud Run service or static hosting
- engine -> Cloud Run job or service
- media-worker -> Cloud Run service
- files/assets -> Cloud Storage
- env vars -> Secret Manager
- image builds -> Artifact Registry / Cloud Build

## Deployment order
1. Provision Cloud SQL.
2. Apply schema and seeds.
3. Create secrets.
4. Build and push images.
5. Deploy api.
6. Deploy admin-ui.
7. Deploy engine.
8. Deploy media-worker.
''')

# shared types
write('packages/shared-types/package.json', '''
{
  "name": "@waterfall/shared-types",
  "version": "0.1.0",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "scripts": { "build": "tsc -p tsconfig.json" }
}
''')
write('packages/shared-types/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('packages/shared-types/src/index.ts', '''
export type Modality = 'text' | 'image' | 'video' | 'audio' | 'data';
export type OutputType = 'string' | 'json' | 'list' | 'html' | 'markdown' | 'url' | 'binary' | 'text';

export interface ValidationRuleRow {
  rule_id: string;
  rule_name: string;
  rule_type: string;
  rule_config_json: any;
  severity: 'hard_fail' | 'error' | 'warning' | 'info';
  error_message: string;
  is_active: boolean;
}

export interface FieldDefinition {
  field_id: string;
  field_name: string;
  section: string;
  field_mode: string;
  waterfall_level: number;
  depends_on: string[];
  outputs_to?: string[];
  execution_policy?: string;
  provider_id?: string | null;
  model_id?: string | null;
  modality?: Modality;
  temperature?: number | null;
  max_tokens?: number | null;
  retry_limit?: number | null;
  si_objective?: string | null;
  si_must_do?: string[] | any;
  si_must_not_do?: string[] | any;
  si_decision_rules?: any;
  dp_template?: string | null;
  dp_required_vars?: string[] | any;
  dp_optional_vars?: string[] | any;
  validation_rule_ids?: string[] | any;
  hard_fail_rule_ids?: string[] | any;
  output_type?: OutputType;
  is_active?: boolean;
}

export interface JobInputPayload {
  content_type?: string;
  keyword?: string;
  location?: string;
  service_data_json?: unknown;
  persona_bio?: string;
  audience_profile?: string;
  brand_voice?: string;
  [key: string]: unknown;
}
''')

# validators
write('packages/validators/package.json', '''
{
  "name": "@waterfall/validators",
  "version": "0.1.0",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "scripts": { "build": "tsc -p tsconfig.json" },
  "dependencies": {
    "@langchain/core": "^0.3.68",
    "@waterfall/shared-types": "workspace:*"
  }
}
''')
write('packages/validators/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('packages/validators/src/index.ts', '''
import { parseJsonMarkdown } from '@langchain/core/output_parsers';
import type { ValidationRuleRow } from '@waterfall/shared-types';

export function normaliseToString(raw: unknown): string {
  if (typeof raw === 'string') return raw;
  try { return JSON.stringify(raw); } catch { return String(raw); }
}

export function tryParseJsonLenient(raw: unknown): any {
  if (raw == null) return raw;
  if (typeof raw === 'object') return raw;
  const s = String(raw).trim();
  if (!s) return s;
  try { return parseJsonMarkdown(s); } catch {}
  try { return JSON.parse(s); } catch {}
  const mObj = s.match(/\{[\s\S]*\}/);
  if (mObj) { try { return JSON.parse(mObj[0]); } catch {} }
  const mArr = s.match(/\[[\s\S]*\]/);
  if (mArr) { try { return JSON.parse(mArr[0]); } catch {} }
  return raw;
}

export function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

export function validateOutput(raw: unknown, rules: ValidationRuleRow[]): void {
  for (const r of rules) {
    if (!r?.is_active) continue;
    const t = String(r.rule_type ?? '').trim().toLowerCase();
    const cfg = r.rule_config_json ?? {};

    const ruleType = (() => {
      if (t === 'word_count') return 'word_count_min';
      if (t === 'json_parse' || t === 'json') return 'json_valid';
      return t;
    })();

    if (ruleType === 'word_count_min') {
      const min = Number(cfg.min ?? 0);
      if (wordCount(normaliseToString(raw)) < min) throw new Error(r.error_message || `Word count < ${min}`);
      continue;
    }
    if (ruleType === 'word_count_range') {
      const min = Number(cfg.min ?? 0);
      const max = Number(cfg.max ?? 999999);
      const wc = wordCount(normaliseToString(raw));
      if (wc < min || wc > max) throw new Error(r.error_message || `Word count not in [${min},${max}]`);
      continue;
    }
    if (ruleType === 'max_length') {
      const max = Number(cfg.max ?? 999999);
      if (normaliseToString(raw).length > max) throw new Error(r.error_message || `Length > ${max}`);
      continue;
    }
    if (ruleType === 'forbidden_terms_absent') {
      const terms: string[] = Array.isArray(cfg.terms) ? cfg.terms : [];
      const s = normaliseToString(raw);
      const found = terms.filter((x) => x && s.includes(x));
      if (found.length) throw new Error(r.error_message || `Forbidden terms: ${found.join(', ')}`);
      continue;
    }
    if (ruleType === 'json_valid') {
      const parsed = tryParseJsonLenient(raw);
      if (typeof raw === 'string' && parsed === raw && (raw.includes('{') || raw.includes('[') || raw.includes('```json'))) {
        throw new Error(r.error_message || 'Output is not valid JSON');
      }
      continue;
    }
    if (ruleType === 'list_min_len') {
      const min = Number(cfg.min ?? 0);
      const parsed = tryParseJsonLenient(raw);
      if (!Array.isArray(parsed) || parsed.length < min) throw new Error(r.error_message || `List length < ${min}`);
      continue;
    }
    if (ruleType === 'regex_match') {
      const pattern = String(cfg.pattern ?? '');
      const flags = String(cfg.flags ?? '');
      const re = new RegExp(pattern, flags);
      if (pattern && !re.test(normaliseToString(raw))) throw new Error(r.error_message || `Regex mismatch: ${pattern}`);
      continue;
    }
    if (ruleType === 'required_contains') {
      const contains = String(cfg.contains ?? '');
      const s = normaliseToString(raw);
      if (contains && !s.includes(contains)) throw new Error(r.error_message || `Missing required content: ${contains}`);
      continue;
    }
    if (ruleType === 'custom') continue;
    throw new Error(`Unknown rule_type '${t}' for rule_id=${r.rule_id}`);
  }
}
''')

# prompt renderer
write('packages/prompt-renderer/package.json', '''
{
  "name": "@waterfall/prompt-renderer",
  "version": "0.1.0",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "scripts": { "build": "tsc -p tsconfig.json" },
  "dependencies": { "nunjucks": "^3.2.4" }
}
''')
write('packages/prompt-renderer/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('packages/prompt-renderer/src/index.ts', '''
import nunjucks from 'nunjucks';

nunjucks.configure({ autoescape: false });

export function renderTemplate(template: string, context: Record<string, unknown>): string {
  return nunjucks.renderString(template, context);
}
''')

# field compiler
write('packages/field-compiler/package.json', '''
{
  "name": "@waterfall/field-compiler",
  "version": "0.1.0",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "scripts": { "build": "tsc -p tsconfig.json" },
  "dependencies": { "@waterfall/shared-types": "workspace:*" }
}
''')
write('packages/field-compiler/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('packages/field-compiler/src/index.ts', '''
import type { FieldDefinition } from '@waterfall/shared-types';

export class FieldCompiler {
  static parseJsonList(input: any): string[] {
    if (!input) return [];
    if (Array.isArray(input)) return input.map(String);
    if (typeof input === 'string') {
      try {
        const parsed = JSON.parse(input);
        return Array.isArray(parsed) ? parsed.map(String) : [];
      } catch {
        return input.split(/[;,]/).map((s) => s.trim()).filter(Boolean);
      }
    }
    return [];
  }

  static compileFields(rawRows: any[]): FieldDefinition[] {
    return rawRows.map((row) => ({
      ...row,
      depends_on: this.parseJsonList(row.depends_on),
      outputs_to: this.parseJsonList(row.outputs_to),
      validation_rule_ids: this.parseJsonList(row.validation_rule_ids),
      hard_fail_rule_ids: this.parseJsonList(row.hard_fail_rule_ids),
      dp_required_vars: this.parseJsonList(row.dp_required_vars),
      dp_optional_vars: this.parseJsonList(row.dp_optional_vars),
      si_must_do: this.parseJsonList(row.si_must_do),
      si_must_not_do: this.parseJsonList(row.si_must_not_do),
      is_active: row.is_active === false ? false : true,
      temperature: row.temperature == null ? 0.7 : Number(row.temperature),
      max_tokens: row.max_tokens == null ? 2000 : Number(row.max_tokens)
    }));
  }

  static getExecutionOrder(fields: FieldDefinition[]): string[] {
    const inDegree = new Map<string, number>();
    const graph = new Map<string, string[]>();
    fields.forEach((f) => {
      inDegree.set(f.field_id, 0);
      graph.set(f.field_id, []);
    });
    fields.forEach((f) => {
      (f.depends_on || []).forEach((depId) => {
        if (!graph.has(depId)) {
          console.warn(`Missing dependency: ${depId} required by ${f.field_id}`);
          return;
        }
        graph.get(depId)!.push(f.field_id);
        inDegree.set(f.field_id, (inDegree.get(f.field_id) || 0) + 1);
      });
    });
    const queue = fields.filter((f) => inDegree.get(f.field_id) === 0).map((f) => f.field_id);
    const order: string[] = [];
    while (queue.length > 0) {
      const u = queue.shift()!;
      order.push(u);
      (graph.get(u) || []).forEach((v) => {
        const newDegree = (inDegree.get(v) || 0) - 1;
        inDegree.set(v, newDegree);
        if (newDegree === 0) queue.push(v);
      });
    }
    if (order.length !== fields.length) {
      const missing = fields.map((f) => f.field_id).filter((id) => !order.includes(id));
      throw new Error(`Dependency cycle detected: ${missing.join(', ')}`);
    }
    return order;
  }
}
''')

# db package
write('packages/db/package.json', '''
{
  "name": "@waterfall/db",
  "version": "0.1.0",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "scripts": { "build": "tsc -p tsconfig.json" },
  "dependencies": {
    "dotenv": "^16.4.5",
    "pg": "^8.13.0"
  }
}
''')
write('packages/db/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('packages/db/schema.sql', '''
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
  runs_count INTEGER DEFAULT 0,
  avg_score DECIMAL(5,2),
  total_cost DECIMAL(10,2) DEFAULT 0,
  is_winner BOOLEAN DEFAULT false,
  UNIQUE(experiment_id, variant_name)
);

CREATE TABLE IF NOT EXISTS job_events (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  job_id UUID REFERENCES jobs(id) ON DELETE CASCADE,
  event_type VARCHAR(50) NOT NULL,
  field_id VARCHAR(100),
  message TEXT,
  metadata JSONB,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
''')

write('packages/db/seeds.sql', '''
INSERT INTO provider_registry (id, display_name, auth_type, rate_limit_rpm) VALUES
('openai', 'OpenAI', 'bearer', 500),
('anthropic', 'Anthropic', 'bearer', 400),
('google', 'Google AI', 'api_key', 300),
('serper', 'Serper', 'api_key', 60)
ON CONFLICT (id) DO NOTHING;

INSERT INTO model_registry (id, provider_id, display_name, modality, context_window, is_deprecated, eol_date, is_allowed, cost_per_1k_input, cost_per_1k_output) VALUES
('gpt-5', 'openai', 'GPT-5', 'text', 128000, false, null, true, 0.0015, 0.002),
('gpt-4o', 'openai', 'GPT-4o', 'text', 128000, false, null, true, 0.0025, 0.01),
('gpt-4o-mini', 'openai', 'GPT-4o Mini', 'text', 128000, false, null, true, 0.00015, 0.0006),
('claude-3-opus-20240229', 'anthropic', 'Claude 3 Opus', 'text', 200000, false, null, true, 0.015, 0.075),
('claude-3-5-sonnet-20240620', 'anthropic', 'Claude 3.5 Sonnet', 'text', 200000, false, null, true, 0.003, 0.015),
('gpt-image-1.5', 'openai', 'GPT Image 1.5', 'image', null, false, null, true, 0.02, 0),
('gpt-image-1', 'openai', 'GPT Image 1', 'image', null, false, null, true, 0.015, 0),
('dall-e-3', 'openai', 'DALL-E 3', 'image', null, true, '2026-05-12', false, 0.04, 0),
('sora-2', 'openai', 'Sora 2', 'video', null, false, null, true, 0.0, 0),
('sora-2-pro', 'openai', 'Sora 2 Pro', 'video', null, false, null, true, 0.0, 0),
('serper-api', 'serper', 'Serper API', 'data', null, false, null, true, 0.0, 0)
ON CONFLICT (id) DO NOTHING;

INSERT INTO validation_rules_registry (rule_id, rule_name, rule_type, rule_config_json, severity, error_message) VALUES
('val_non_empty', 'Non-empty value', 'required_contains', '{"contains":""}', 'hard_fail', 'Input cannot be empty'),
('val_json', 'Valid JSON', 'json_valid', '{}', 'error', 'Output must be valid JSON'),
('val_list_min_3', 'Minimum 3 items', 'list_min_len', '{"min":3}', 'error', 'List must contain at least 3 items'),
('val_max_chars_60', 'Max 60 chars', 'max_length', '{"max":60}', 'error', 'Field exceeds 60 characters'),
('val_max_chars_160', 'Max 160 chars', 'max_length', '{"max":160}', 'error', 'Field exceeds 160 characters'),
('val_min_3000', 'Minimum 3000 words', 'word_count_min', '{"min":3000}', 'hard_fail', 'Content depth insufficient (min 3000 words)'),
('val_html_valid', 'Looks like HTML', 'regex_match', '{"pattern":"<[a-z][\\s\\S]*>"}', 'warning', 'Output does not appear to be HTML'),
('val_intent_enum', 'Intent enum', 'regex_match', '{"pattern":"^(informational|transactional|commercial|local_service)$"}', 'error', 'Invalid intent enum value'),
('val_word_count_range_75_150', 'BLUF 75-150 words', 'word_count_range', '{"min":75,"max":150}', 'error', 'BLUF must be 75-150 words')
ON CONFLICT (rule_id) DO NOTHING;

INSERT INTO field_library (
  field_id, field_name, section, field_mode, waterfall_level, depends_on,
  si_objective, si_must_do, si_must_not_do, dp_template,
  provider_id, model_id, modality, temperature, max_tokens,
  validation_rule_ids, output_type, is_active
) VALUES
(
  'L1-001', 'keyword', 'Core', 'input', 1, '{}',
  'Define the primary target keyword phrase for the page.', ARRAY['Accept exact phrase as typed'], ARRAY['Do not modify the keyword'], '{{ keyword }}',
  null, null, 'text', 0.0, 100,
  ARRAY['val_non_empty'], 'string', true
),
(
  'L1-002', 'location', 'GEO', 'input', 1, '{}',
  'Define the geographic target for local SEO relevance.', ARRAY['Use the provided location'], ARRAY['Do not invent a location'], '{{ location }}',
  null, null, 'text', 0.0, 50,
  ARRAY[]::text[], 'string', true
),
(
  'L2-101', 'search_intent', 'Strategy', 'derived', 2, ARRAY['L1-001','L1-002'],
  'Classify search intent to determine page architecture.', ARRAY['Return JSON with intent and why'], ARRAY['Do not invent new intent labels'],
  'Analyze the search intent for the keyword "{{ keyword }}" in location "{{ location }}". Return a JSON object with keys intent and why. Allowed intents: informational, transactional, commercial, local_service.',
  'openai', 'gpt-4o', 'text', 0.1, 400,
  ARRAY['val_json','val_intent_enum'], 'json', true
)
ON CONFLICT DO NOTHING;
''')

write('packages/db/src/index.ts', '''
import 'dotenv/config';
import { Pool } from 'pg';

export const pool = new Pool({
  connectionString: process.env.DATABASE_URL
});
''')
write('packages/db/src/init.ts', '''
import 'dotenv/config';
import { readFileSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { pool } from './index.js';

const __dirname = dirname(fileURLToPath(import.meta.url));

async function main() {
  const schema = readFileSync(join(__dirname, '..', 'schema.sql'), 'utf-8');
  await pool.query(schema);
  console.log('Schema applied');
  await pool.end();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
''')
write('packages/db/src/seed.ts', '''
import 'dotenv/config';
import { readFileSync } from 'fs';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { pool } from './index.js';

const __dirname = dirname(fileURLToPath(import.meta.url));

async function main() {
  const seeds = readFileSync(join(__dirname, '..', 'seeds.sql'), 'utf-8');
  await pool.query(seeds);
  console.log('Seeds applied');
  await pool.end();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
''')

# API app
write('apps/api/package.json', '''
{
  "name": "@waterfall/api",
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "build": "tsc -p tsconfig.json",
    "start": "node dist/index.js",
    "dev": "tsx src/index.ts"
  },
  "dependencies": {
    "@fastify/cors": "^10.0.1",
    "dotenv": "^16.4.5",
    "fastify": "^5.0.0",
    "pg": "^8.13.0",
    "uuid": "^10.0.0",
    "@waterfall/db": "workspace:*",
    "@waterfall/field-compiler": "workspace:*"
  }
}
''')
write('apps/api/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('apps/api/src/db.ts', '''
export { pool } from '@waterfall/db';
''')
write('apps/api/src/index.ts', '''
import 'dotenv/config';
import Fastify from 'fastify';
import cors from '@fastify/cors';
import { fieldRoutes } from './routes/fields.js';
import { jobRoutes } from './routes/jobs.js';
import { experimentRoutes } from './routes/experiments.js';
import { registryRoutes } from './routes/registries.js';

const app = Fastify({ logger: true });
await app.register(cors, { origin: true });

app.get('/health', async () => ({ status: 'ok' }));
await app.register(fieldRoutes, { prefix: '/api/fields' });
await app.register(jobRoutes, { prefix: '/api/jobs' });
await app.register(experimentRoutes, { prefix: '/api/experiments' });
await app.register(registryRoutes, { prefix: '/api/registries' });

const port = Number(process.env.API_PORT || 4000);
app.listen({ port, host: '0.0.0.0' }).catch((err) => {
  app.log.error(err);
  process.exit(1);
});
''')
write('apps/api/src/routes/fields.ts', '''
import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';
import { FieldCompiler } from '@waterfall/field-compiler';

export async function fieldRoutes(app: FastifyInstance) {
  app.get('/', async () => {
    const { rows } = await pool.query(`SELECT * FROM field_library WHERE is_active = true AND valid_to IS NULL ORDER BY waterfall_level, field_id`);
    return rows;
  });

  app.get('/graph', async () => {
    const { rows } = await pool.query(`SELECT field_id, field_name, model_id, depends_on FROM field_library WHERE is_active = true AND valid_to IS NULL ORDER BY waterfall_level, field_id`);
    const compiled = FieldCompiler.compileFields(rows);
    const nodes = compiled.map((f) => ({ id: f.field_id, label: f.field_name, type: 'field', model_id: f.model_id }));
    const edges = compiled.flatMap((f) => (f.depends_on || []).map((dep) => ({ id: `${dep}->${f.field_id}`, source: dep, target: f.field_id, type: 'depends_on' })));
    return { nodes, edges, order: FieldCompiler.getExecutionOrder(compiled) };
  });

  app.put('/:fieldId', async (req) => {
    const { fieldId } = req.params as { fieldId: string };
    const body = req.body as Record<string, any>;
    const allowed = ['field_name','section','field_mode','waterfall_level','depends_on','outputs_to','si_objective','si_must_do','si_must_not_do','si_decision_rules','dp_template','dp_required_vars','dp_optional_vars','provider_id','model_id','modality','temperature','max_tokens','retry_limit','validation_rule_ids','hard_fail_rule_ids','output_type','is_active','notes'];
    const keys = Object.keys(body).filter((k) => allowed.includes(k));
    if (!keys.length) return { ok: false, message: 'No valid fields to update' };
    const setClause = keys.map((k, i) => `${k}=$${i+1}`).join(', ');
    const values = keys.map((k) => body[k]);
    values.push(fieldId);
    await pool.query(`UPDATE field_library SET ${setClause}, updated_at = now() WHERE field_id = $${values.length} AND valid_to IS NULL`, values);
    return { ok: true };
  });

  app.post('/compile', async () => {
    const { rows } = await pool.query(`SELECT * FROM field_library WHERE is_active = true AND valid_to IS NULL ORDER BY waterfall_level, field_id`);
    const compiled = FieldCompiler.compileFields(rows);
    return { order: FieldCompiler.getExecutionOrder(compiled), fields: compiled };
  });
}
''')
write('apps/api/src/routes/jobs.ts', '''
import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';
import { v4 as uuidv4 } from 'uuid';

export async function jobRoutes(app: FastifyInstance) {
  app.get('/', async () => {
    const { rows } = await pool.query(`SELECT * FROM jobs ORDER BY created_at DESC LIMIT 100`);
    return rows;
  });

  app.get('/:jobId', async (req) => {
    const { jobId } = req.params as { jobId: string };
    const job = await pool.query(`SELECT * FROM jobs WHERE id = $1 OR thread_id = $1`, [jobId]);
    const fieldValues = await pool.query(`SELECT * FROM field_values WHERE job_id = (SELECT id FROM jobs WHERE id = $1 OR thread_id = $1) ORDER BY started_at NULLS LAST, completed_at NULLS LAST`, [jobId]);
    const context = await pool.query(`SELECT * FROM runtime_context WHERE job_id = (SELECT id FROM jobs WHERE id = $1 OR thread_id = $1) ORDER BY context_key`, [jobId]);
    return { job: job.rows[0] ?? null, field_values: fieldValues.rows, runtime_context: context.rows };
  });

  app.post('/', async (req, reply) => {
    const body = req.body as Record<string, any>;
    const id = uuidv4();
    const threadId = id;
    const contentType = String(body.content_type || 'local_service');
    await pool.query(`INSERT INTO jobs (id, thread_id, content_type, entity, location, service, status, input_payload_json) VALUES ($1,$2,$3,$4,$5,$6,'pending',$7)`, [
      id,
      threadId,
      contentType,
      body.keyword || null,
      body.location || null,
      body.service || null,
      JSON.stringify(body)
    ]);

    const seedMap = [
      ['keyword', body.keyword],
      ['location', body.location],
      ['service_data_json', body.service_data_json],
      ['persona_bio', body.persona_bio],
      ['persona_profile', body.persona_bio],
      ['audience_profile', body.audience_profile],
      ['brand_voice', body.brand_voice],
      ['site_base_url', process.env.SITE_BASE_URL || 'https://example.com']
    ].filter(([, value]) => value !== undefined && value !== null);

    for (const [key, value] of seedMap) {
      await pool.query(`INSERT INTO runtime_context (job_id, context_key, context_value) VALUES ($1,$2,$3) ON CONFLICT (job_id, context_key) DO UPDATE SET context_value = EXCLUDED.context_value, updated_at = now()`, [id, key, JSON.stringify(value)]);
    }

    reply.code(201);
    return { job_id: id, thread_id: threadId, status: 'pending' };
  });
}
''')
write('apps/api/src/routes/experiments.ts', '''
import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';
import { v4 as uuidv4 } from 'uuid';

export async function experimentRoutes(app: FastifyInstance) {
  app.get('/', async () => {
    const { rows } = await pool.query(`SELECT * FROM experiments ORDER BY created_at DESC LIMIT 100`);
    return rows;
  });

  app.post('/', async (req) => {
    const body = req.body as Record<string, any>;
    const id = uuidv4();
    await pool.query(`INSERT INTO experiments (id, experiment_name, base_field_id, status) VALUES ($1,$2,$3,'draft')`, [id, body.experiment_name, body.base_field_id]);
    return { experiment_id: id, ok: true };
  });

  app.post('/:experimentId/variants', async (req) => {
    const { experimentId } = req.params as { experimentId: string };
    const body = req.body as Record<string, any>;
    const id = uuidv4();
    await pool.query(`INSERT INTO experiment_variants (id, experiment_id, variant_name, si_objective, dp_template, model_id, temperature) VALUES ($1,$2,$3,$4,$5,$6,$7)`, [id, experimentId, body.variant_name, body.si_objective ?? null, body.dp_template ?? null, body.model_id ?? null, body.temperature ?? null]);
    return { variant_id: id, ok: true };
  });
}
''')
write('apps/api/src/routes/registries.ts', '''
import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';

export async function registryRoutes(app: FastifyInstance) {
  app.get('/models', async () => {
    const { rows } = await pool.query(`SELECT * FROM model_registry WHERE is_allowed = true ORDER BY modality, id`);
    return rows;
  });
  app.get('/validation-rules', async () => {
    const { rows } = await pool.query(`SELECT * FROM validation_rules_registry WHERE is_active = true ORDER BY rule_name`);
    return rows;
  });
}
''')

# engine app
write('apps/engine/package.json', '''
{
  "name": "@waterfall/engine",
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "build": "tsc -p tsconfig.json",
    "start": "node dist/index.js",
    "dev": "tsx src/index.ts"
  },
  "dependencies": {
    "@langchain/core": "^0.3.68",
    "@langchain/langgraph": "^0.2.74",
    "@langchain/langgraph-checkpoint-postgres": "^0.0.12",
    "@waterfall/db": "workspace:*",
    "@waterfall/field-compiler": "workspace:*",
    "@waterfall/prompt-renderer": "workspace:*",
    "@waterfall/shared-types": "workspace:*",
    "@waterfall/validators": "workspace:*",
    "dotenv": "^16.4.5",
    "openai": "^4.104.0",
    "pg": "^8.13.0"
  }
}
''')
write('apps/engine/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('apps/engine/src/providers/openai.ts', '''
import OpenAI from 'openai';

const client = new OpenAI({ apiKey: process.env.OPENAI_API_KEY });

export async function callOpenAIText(args: {
  model: string;
  system: string;
  prompt: string;
  max_output_tokens?: number;
  temperature?: number;
  safety_identifier?: string;
}): Promise<string> {
  const resp = await client.responses.create({
    model: args.model,
    input: [
      { role: 'system', content: args.system },
      { role: 'user', content: args.prompt }
    ],
    max_output_tokens: args.max_output_tokens ?? 2000,
    temperature: args.temperature ?? 0.7,
    ...(args.safety_identifier ? { safety_identifier: args.safety_identifier } : {})
  } as any);
  return (resp as any).output_text ?? '';
}

export async function callOpenAIImage(args: {
  model: string;
  prompt: string;
  size?: '1024x1024' | '1024x1792' | '1792x1024';
  quality?: 'low' | 'medium' | 'high' | 'standard';
  background?: 'transparent' | 'opaque' | 'auto';
}): Promise<{ url?: string; b64_json?: string }> {
  const result = await client.images.generate({
    model: args.model,
    prompt: args.prompt,
    size: args.size ?? '1024x1024',
    quality: args.quality as any,
    background: args.background as any
  } as any);
  const first = (result as any).data?.[0];
  return { url: first?.url, b64_json: first?.b64_json };
}
''')
write('apps/engine/src/executor.ts', '''
import { pool } from '@waterfall/db';
import { renderTemplate } from '@waterfall/prompt-renderer';
import { tryParseJsonLenient, validateOutput } from '@waterfall/validators';
import { callOpenAIImage, callOpenAIText } from './providers/openai.js';
import type { FieldDefinition, ValidationRuleRow } from '@waterfall/shared-types';

export async function loadRules(ruleIds: string[]): Promise<ValidationRuleRow[]> {
  if (!ruleIds.length) return [];
  const { rows } = await pool.query(`SELECT rule_id, rule_name, rule_type, rule_config_json, severity, error_message, is_active FROM validation_rules_registry WHERE rule_id = ANY($1::text[])`, [ruleIds]);
  return rows;
}

export async function runSingleField(field: FieldDefinition, jobId: string, context: Record<string, any>) {
  const missing = (field.depends_on || []).filter((dep) => !(dep in context));
  if (missing.length) throw new Error(`Missing dependencies for ${field.field_id}: ${missing.join(', ')}`);

  const system = [
    field.si_objective || '',
    ...(Array.isArray(field.si_must_do) ? field.si_must_do : []),
    ...(Array.isArray(field.si_must_not_do) ? (field.si_must_not_do as string[]).map((x) => `MUST NOT: ${x}`) : [])
  ].filter(Boolean).join('\n');

  const prompt = renderTemplate(field.dp_template || '', context);
  const { rows: modelRows } = await pool.query(`SELECT * FROM model_registry WHERE id = $1`, [field.model_id]);
  const modelMeta = modelRows[0];
  if (field.model_id && !modelMeta) throw new Error(`Model not found: ${field.model_id}`);
  if (modelMeta?.is_deprecated || modelMeta?.is_allowed === false) throw new Error(`Blocked model: ${field.model_id}`);

  let raw: any = null;
  const startedAt = new Date();
  const modality = field.modality || modelMeta?.modality || 'text';

  if (!field.model_id) {
    raw = context[field.field_id] ?? null;
  } else if (modality === 'text') {
    raw = await callOpenAIText({
      model: field.model_id!,
      system,
      prompt,
      max_output_tokens: field.max_tokens ?? 2000,
      temperature: field.temperature ?? 0.7
    });
  } else if (modality === 'image') {
    raw = await callOpenAIImage({ model: field.model_id!, prompt });
  } else if (modality === 'video') {
    raw = { status: 'pending', provider: field.provider_id, model: field.model_id, prompt };
  } else {
    raw = { status: 'unsupported_modality', modality };
  }

  let normalized = raw;
  if ((field.output_type === 'json' || field.output_type === 'list') && typeof raw === 'string') {
    normalized = tryParseJsonLenient(raw);
  }

  const rules = await loadRules([...(field.validation_rule_ids || []), ...(field.hard_fail_rule_ids || [])]);
  validateOutput(normalized, rules);

  const completedAt = new Date();
  const latency = completedAt.getTime() - startedAt.getTime();

  await pool.query(`INSERT INTO field_values (job_id, field_id, value_text, value_json, output_type, model_used, latency_ms, started_at, completed_at, validation_status) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'passed')`, [
    jobId,
    field.field_id,
    typeof normalized === 'string' ? normalized : null,
    JSON.stringify(typeof normalized === 'string' ? { value: normalized } : normalized),
    field.output_type || 'json',
    field.model_id || null,
    latency,
    startedAt,
    completedAt
  ]);

  await pool.query(`INSERT INTO runtime_context (job_id, context_key, context_value) VALUES ($1,$2,$3) ON CONFLICT (job_id, context_key) DO UPDATE SET context_value = EXCLUDED.context_value, updated_at = now()`, [jobId, field.field_name || field.field_id, JSON.stringify(normalized)]);
  await pool.query(`INSERT INTO runtime_context (job_id, context_key, context_value) VALUES ($1,$2,$3) ON CONFLICT (job_id, context_key) DO UPDATE SET context_value = EXCLUDED.context_value, updated_at = now()`, [jobId, field.field_id, JSON.stringify(normalized)]);

  return normalized;
}
''')
write('apps/engine/src/index.ts', '''
import 'dotenv/config';
import { pool } from '@waterfall/db';
import { FieldCompiler } from '@waterfall/field-compiler';
import { runSingleField } from './executor.js';

async function loadContext(jobId: string): Promise<Record<string, any>> {
  const { rows } = await pool.query(`SELECT context_key, context_value FROM runtime_context WHERE job_id = $1`, [jobId]);
  return Object.fromEntries(rows.map((r) => [r.context_key, r.context_value]));
}

async function runJob(jobId: string) {
  await pool.query(`UPDATE jobs SET status = 'running', updated_at = now() WHERE id = $1`, [jobId]);
  const { rows } = await pool.query(`SELECT * FROM field_library WHERE is_active = true AND valid_to IS NULL ORDER BY waterfall_level, field_id`);
  const fields = FieldCompiler.compileFields(rows);
  const order = FieldCompiler.getExecutionOrder(fields);
  let context = await loadContext(jobId);

  for (const fieldId of order) {
    const field = fields.find((f) => f.field_id === fieldId)!;
    if (context[field.field_id] !== undefined || context[field.field_name] !== undefined) continue;
    try {
      const output = await runSingleField(field, jobId, context);
      context = { ...context, [field.field_id]: output, [field.field_name]: output };
      await pool.query(`INSERT INTO job_events (job_id, event_type, field_id, message) VALUES ($1,'field_completed',$2,$3)`, [jobId, field.field_id, `Completed ${field.field_id}`]);
    } catch (err: any) {
      await pool.query(`UPDATE jobs SET status = 'failed', updated_at = now() WHERE id = $1`, [jobId]);
      await pool.query(`INSERT INTO job_events (job_id, event_type, field_id, message, metadata) VALUES ($1,'field_failed',$2,$3,$4)`, [jobId, field.field_id, err.message, JSON.stringify({ error: err.message })]);
      throw err;
    }
  }

  await pool.query(`UPDATE jobs SET status = 'completed', updated_at = now() WHERE id = $1`, [jobId]);
}

async function poll() {
  while (true) {
    const { rows } = await pool.query(`SELECT id FROM jobs WHERE status = 'pending' ORDER BY created_at ASC LIMIT 1`);
    if (rows.length) {
      const jobId = rows[0].id;
      console.log(`Running job ${jobId}`);
      try { await runJob(jobId); } catch (err) { console.error(err); }
    }
    await new Promise((r) => setTimeout(r, 5000));
  }
}

poll().catch((err) => {
  console.error(err);
  process.exit(1);
});
''')

# media worker
write('apps/media-worker/package.json', '''
{
  "name": "@waterfall/media-worker",
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "build": "tsc -p tsconfig.json",
    "start": "node dist/index.js",
    "dev": "tsx src/index.ts"
  },
  "dependencies": {
    "@waterfall/db": "workspace:*",
    "dotenv": "^16.4.5",
    "openai": "^4.104.0"
  }
}
''')
write('apps/media-worker/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "include": ["src"]
}
''')
write('apps/media-worker/src/index.ts', '''
import 'dotenv/config';
import { pool } from '@waterfall/db';
import OpenAI from 'openai';

const openai = new OpenAI({ apiKey: process.env.OPENAI_API_KEY });

async function pollPendingJobs() {
  const { rows } = await pool.query(`SELECT * FROM media_generation_jobs WHERE status IN ('queued','processing') AND next_poll_at < now() LIMIT 10`);
  for (const job of rows) {
    try {
      if (job.provider === 'openai' && job.external_job_id) {
        // Placeholder because the exact SDK surface may vary. Keep polling via REST in production.
        const status = await openai.videos.retrieve(job.external_job_id as string) as any;
        if (status.status === 'completed') {
          const assetUrl = status.download_url || null;
          await pool.query(`UPDATE media_generation_jobs SET status='completed', asset_url=$1, completed_at=now() WHERE id = $2`, [assetUrl, job.id]);
        } else if (status.status === 'failed') {
          await pool.query(`UPDATE media_generation_jobs SET status='failed', metadata=$1 WHERE id = $2`, [JSON.stringify({ error: status.error || 'failed' }), job.id]);
        } else {
          await pool.query(`UPDATE media_generation_jobs SET status='processing', next_poll_at = now() + interval '30 seconds', retry_count = retry_count + 1 WHERE id = $1`, [job.id]);
        }
      }
    } catch (err: any) {
      console.error(`Failed to poll media job ${job.id}`, err);
    }
  }
}

setInterval(() => {
  pollPendingJobs().catch(console.error);
}, 30000);

console.log('Media worker started');
''')

# admin ui
write('apps/admin-ui/package.json', '''
{
  "name": "@waterfall/admin-ui",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "scripts": {
    "build": "vite build",
    "dev": "vite --host 0.0.0.0",
    "start": "vite --host 0.0.0.0"
  },
  "dependencies": {
    "ag-grid-community": "^32.2.1",
    "ag-grid-react": "^32.2.1",
    "react": "^18.3.1",
    "react-dom": "^18.3.1",
    "reactflow": "^11.11.4"
  },
  "devDependencies": {
    "@types/react": "^18.3.3",
    "@types/react-dom": "^18.3.0",
    "@vitejs/plugin-react": "^4.3.1",
    "typescript": "^5.6.3",
    "vite": "^5.4.8"
  }
}
''')
write('apps/admin-ui/tsconfig.json', '''
{
  "extends": "../../tsconfig.base.json",
  "compilerOptions": { "jsx": "react-jsx", "module": "ESNext", "moduleResolution": "Bundler" },
  "include": ["src", "vite.config.ts"]
}
''')
write('apps/admin-ui/vite.config.ts', '''
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: { port: 3000, host: '0.0.0.0' }
});
''')
write('apps/admin-ui/index.html', '''
<!doctype html>
<html>
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Waterfall Content OS</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
''')
write('apps/admin-ui/src/main.tsx', '''
import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
''')
write('apps/admin-ui/src/services/api.ts', '''
const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:4000';

export async function getJson(path: string) {
  const res = await fetch(`${API_URL}${path}`);
  if (!res.ok) throw new Error(`Failed GET ${path}`);
  return res.json();
}

export async function putJson(path: string, body: any) {
  const res = await fetch(`${API_URL}${path}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (!res.ok) throw new Error(`Failed PUT ${path}`);
  return res.json();
}

export async function postJson(path: string, body: any) {
  const res = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (!res.ok) throw new Error(`Failed POST ${path}`);
  return res.json();
}
''')
write('apps/admin-ui/src/App.tsx', '''
import { useState } from 'react';
import FieldLibraryScreen from './screens/FieldLibrary';
import DependencyGraphScreen from './screens/DependencyGraph';
import JobsScreen from './screens/Jobs';
import ExperimentsScreen from './screens/Experiments';

export default function App() {
  const [tab, setTab] = useState<'fields'|'graph'|'jobs'|'experiments'>('fields');
  return (
    <div style={{ fontFamily: 'sans-serif' }}>
      <header style={{ display: 'flex', gap: 12, padding: 12, borderBottom: '1px solid #ddd' }}>
        <strong>Waterfall Content OS</strong>
        <button onClick={() => setTab('fields')}>Fields</button>
        <button onClick={() => setTab('graph')}>Graph</button>
        <button onClick={() => setTab('jobs')}>Jobs</button>
        <button onClick={() => setTab('experiments')}>Experiments</button>
      </header>
      {tab === 'fields' && <FieldLibraryScreen />}
      {tab === 'graph' && <DependencyGraphScreen />}
      {tab === 'jobs' && <JobsScreen />}
      {tab === 'experiments' && <ExperimentsScreen />}
    </div>
  );
}
''')
write('apps/admin-ui/src/screens/FieldLibrary.tsx', '''
import { useEffect, useMemo, useState } from 'react';
import { AgGridReact } from 'ag-grid-react';
import 'ag-grid-community/styles/ag-grid.css';
import 'ag-grid-community/styles/ag-theme-alpine.css';
import { getJson, putJson } from '../services/api';

export default function FieldLibraryScreen() {
  const [rows, setRows] = useState<any[]>([]);
  const [models, setModels] = useState<string[]>([]);

  useEffect(() => {
    getJson('/api/fields').then(setRows).catch(console.error);
    getJson('/api/registries/models').then((data) => setModels(data.map((m: any) => m.id || m.model_id))).catch(console.error);
  }, []);

  const columnDefs = useMemo(() => [
    { field: 'field_id', headerName: 'ID', editable: false, width: 120 },
    { field: 'field_name', headerName: 'Name', editable: true, width: 180 },
    { field: 'section', headerName: 'Section', editable: true, width: 120 },
    { field: 'waterfall_level', headerName: 'Level', editable: true, width: 90 },
    { field: 'field_mode', headerName: 'Mode', editable: true, width: 110 },
    { field: 'model_id', headerName: 'Model', editable: true, width: 180, cellEditor: 'agSelectCellEditor', cellEditorParams: { values: models } },
    { field: 'modality', headerName: 'Modality', editable: true, width: 110 },
    { field: 'temperature', headerName: 'Temp', editable: true, width: 90 },
    { field: 'max_tokens', headerName: 'Max Tokens', editable: true, width: 120 },
    { field: 'depends_on', headerName: 'Depends On', editable: true, width: 220, valueFormatter: (p: any) => Array.isArray(p.value) ? p.value.join(', ') : p.value },
    { field: 'si_objective', headerName: 'System Objective', editable: true, width: 300 },
    { field: 'dp_template', headerName: 'Dynamic Prompt', editable: true, width: 400 },
    { field: 'is_active', headerName: 'Active', editable: true, width: 90 }
  ], [models]);

  async function onCellValueChanged(event: any) {
    const row = event.data;
    await putJson(`/api/fields/${row.field_id}`, row);
  }

  return (
    <div className="ag-theme-alpine" style={{ height: 'calc(100vh - 60px)', width: '100%' }}>
      <AgGridReact rowData={rows} columnDefs={columnDefs} onCellValueChanged={onCellValueChanged} defaultColDef={{ resizable: true, sortable: true, filter: true }} />
    </div>
  );
}
''')
write('apps/admin-ui/src/screens/DependencyGraph.tsx', '''
import { useEffect, useMemo } from 'react';
import { getJson } from '../services/api';
import ReactFlow, { Background, Controls, useNodesState, useEdgesState } from 'reactflow';
import 'reactflow/dist/style.css';

export default function DependencyGraphScreen() {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);

  useEffect(() => {
    getJson('/api/fields/graph').then((data) => {
      const ns = data.nodes.map((n: any, idx: number) => ({ id: n.id, data: { label: `${n.id}: ${n.label}` }, position: { x: (idx % 4) * 250, y: Math.floor(idx / 4) * 120 } }));
      const es = data.edges.map((e: any) => ({ id: e.id, source: e.source, target: e.target }));
      setNodes(ns);
      setEdges(es);
    }).catch(console.error);
  }, [setNodes, setEdges]);

  return (
    <div style={{ height: 'calc(100vh - 60px)' }}>
      <ReactFlow nodes={nodes} edges={edges} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} fitView>
        <Background />
        <Controls />
      </ReactFlow>
    </div>
  );
}
''')
write('apps/admin-ui/src/screens/Jobs.tsx', '''
import { useEffect, useState } from 'react';
import { getJson, postJson } from '../services/api';

export default function JobsScreen() {
  const [jobs, setJobs] = useState<any[]>([]);
  const [form, setForm] = useState({ content_type: 'local_service', keyword: '', location: '', service_data_json: { service_name: 'Example Service' }, persona_bio: '', audience_profile: '' });

  async function refresh() { setJobs(await getJson('/api/jobs')); }
  useEffect(() => { refresh().catch(console.error); }, []);

  async function createJob() {
    await postJson('/api/jobs', form);
    await refresh();
  }

  return (
    <div style={{ padding: 16 }}>
      <h2>Create Job</h2>
      <div style={{ display: 'grid', gap: 8, maxWidth: 700 }}>
        <input placeholder="keyword" value={form.keyword} onChange={(e) => setForm({ ...form, keyword: e.target.value })} />
        <input placeholder="location" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} />
        <textarea placeholder="persona_bio" value={form.persona_bio} onChange={(e) => setForm({ ...form, persona_bio: e.target.value })} />
        <input placeholder="audience_profile" value={form.audience_profile} onChange={(e) => setForm({ ...form, audience_profile: e.target.value })} />
        <button onClick={createJob}>Create Job</button>
      </div>
      <h2>Recent Jobs</h2>
      <pre>{JSON.stringify(jobs, null, 2)}</pre>
    </div>
  );
}
''')
write('apps/admin-ui/src/screens/Experiments.tsx', '''
import { useEffect, useState } from 'react';
import { getJson, postJson } from '../services/api';

export default function ExperimentsScreen() {
  const [experiments, setExperiments] = useState<any[]>([]);
  const [name, setName] = useState('');
  const [baseField, setBaseField] = useState('L2-101');

  async function refresh() { setExperiments(await getJson('/api/experiments')); }
  useEffect(() => { refresh().catch(console.error); }, []);

  async function createExperiment() {
    await postJson('/api/experiments', { experiment_name: name, base_field_id: baseField });
    setName('');
    await refresh();
  }

  return (
    <div style={{ padding: 16 }}>
      <h2>Experiments</h2>
      <div style={{ display: 'flex', gap: 8 }}>
        <input value={name} placeholder="Experiment name" onChange={(e) => setName(e.target.value)} />
        <input value={baseField} placeholder="Base field id" onChange={(e) => setBaseField(e.target.value)} />
        <button onClick={createExperiment}>Create</button>
      </div>
      <pre>{JSON.stringify(experiments, null, 2)}</pre>
    </div>
  );
}
''')

# infra docker
write('infra/docker/docker-compose.yml', '''
version: '3.8'
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: waterfall_os
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: localdev
    ports:
      - '5432:5432'
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ../../packages/db/schema.sql:/docker-entrypoint-initdb.d/00-schema.sql
      - ../../packages/db/seeds.sql:/docker-entrypoint-initdb.d/01-seeds.sql

  api:
    image: node:20-alpine
    working_dir: /app
    command: sh -lc "corepack enable && pnpm install && pnpm --filter @waterfall/api dev"
    ports:
      - '4000:4000'
    environment:
      DATABASE_URL: postgresql://postgres:localdev@postgres:5432/waterfall_os
      API_PORT: 4000
      SITE_BASE_URL: ${SITE_BASE_URL:-https://example.com}
    env_file:
      - ../../.env.local
    volumes:
      - ../../:/app
    depends_on:
      - postgres

  admin-ui:
    image: node:20-alpine
    working_dir: /app
    command: sh -lc "corepack enable && pnpm install && pnpm --filter @waterfall/admin-ui dev"
    ports:
      - '3000:3000'
    environment:
      VITE_API_URL: http://localhost:4000
    volumes:
      - ../../:/app
    depends_on:
      - api

  engine:
    image: node:20-alpine
    working_dir: /app
    command: sh -lc "corepack enable && pnpm install && pnpm --filter @waterfall/engine dev"
    environment:
      DATABASE_URL: postgresql://postgres:localdev@postgres:5432/waterfall_os
    env_file:
      - ../../.env.local
    volumes:
      - ../../:/app
    depends_on:
      - postgres

  media-worker:
    image: node:20-alpine
    working_dir: /app
    command: sh -lc "corepack enable && pnpm install && pnpm --filter @waterfall/media-worker dev"
    environment:
      DATABASE_URL: postgresql://postgres:localdev@postgres:5432/waterfall_os
    env_file:
      - ../../.env.local
    volumes:
      - ../../:/app
    depends_on:
      - postgres

volumes:
  postgres_data:
''')

# infra gcp
write('infra/gcp/cloudbuild.yaml', '''
steps:
  - name: 'gcr.io/cloud-builders/docker'
    args: ['build', '-t', 'gcr.io/$PROJECT_ID/api:$SHORT_SHA', '-f', 'apps/api/Dockerfile', '.']
  - name: 'gcr.io/cloud-builders/docker'
    args: ['build', '-t', 'gcr.io/$PROJECT_ID/admin-ui:$SHORT_SHA', '-f', 'apps/admin-ui/Dockerfile', '.']
  - name: 'gcr.io/cloud-builders/docker'
    args: ['build', '-t', 'gcr.io/$PROJECT_ID/engine:$SHORT_SHA', '-f', 'apps/engine/Dockerfile', '.']
  - name: 'gcr.io/cloud-builders/docker'
    args: ['build', '-t', 'gcr.io/$PROJECT_ID/media-worker:$SHORT_SHA', '-f', 'apps/media-worker/Dockerfile', '.']
images:
  - 'gcr.io/$PROJECT_ID/api:$SHORT_SHA'
  - 'gcr.io/$PROJECT_ID/admin-ui:$SHORT_SHA'
  - 'gcr.io/$PROJECT_ID/engine:$SHORT_SHA'
  - 'gcr.io/$PROJECT_ID/media-worker:$SHORT_SHA'
''')
write('infra/gcp/main.tf', '''
terraform {
  required_providers {
    google = {
      source = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

variable "project_id" { type = string }
variable "region" { type = string  default = "us-central1" }

resource "google_sql_database_instance" "main" {
  name             = "waterfall-postgres"
  database_version = "POSTGRES_16"
  region           = var.region
  settings {
    tier = "db-f1-micro"
    ip_configuration {
      ipv4_enabled = true
    }
  }
}

resource "google_secret_manager_secret" "openai_key" {
  secret_id = "openai-api-key"
  replication { auto {} }
}
''')
write('infra/gcp/deploy.sh', '''
#!/usr/bin/env bash
set -euo pipefail
PROJECT_ID=${PROJECT_ID:?set PROJECT_ID}
REGION=${REGION:-us-central1}

gcloud run deploy waterfall-api \
  --image gcr.io/${PROJECT_ID}/api:latest \
  --region ${REGION} \
  --platform managed

gcloud run deploy waterfall-admin-ui \
  --image gcr.io/${PROJECT_ID}/admin-ui:latest \
  --region ${REGION} \
  --platform managed

gcloud run deploy waterfall-engine \
  --image gcr.io/${PROJECT_ID}/engine:latest \
  --region ${REGION} \
  --platform managed

gcloud run deploy waterfall-media-worker \
  --image gcr.io/${PROJECT_ID}/media-worker:latest \
  --region ${REGION} \
  --platform managed
''')

# Dockerfiles
for app in ['api','engine','media-worker','admin-ui']:
    write(f'apps/{app}/Dockerfile', f'''
    FROM node:20-alpine
    WORKDIR /app
    RUN corepack enable
    COPY package.json pnpm-workspace.yaml tsconfig.base.json ./
    COPY apps ./apps
    COPY packages ./packages
    RUN pnpm install
    RUN pnpm --filter @waterfall/{app} build
    EXPOSE {'3000' if app=='admin-ui' else '4000'}
    CMD [{json.dumps('pnpm')}, {json.dumps('--filter')}, {json.dumps(f'@waterfall/{app}')}, {json.dumps('start')}]
    ''')

# sample imports / examples
write('examples/sample_job.json', '''
{
  "content_type": "local_service",
  "keyword": "boiler repair",
  "location": "Kensington, London",
  "service_data_json": {
    "service_name": "Boiler Repair",
    "hours": "24/7",
    "coverage": ["Kensington", "Chelsea", "Westminster"]
  },
  "persona_bio": "Gas Safe engineer with 15 years experience",
  "audience_profile": "Affluent homeowners",
  "brand_voice": "Professional, plainspoken, lightly dry"
}
''')

write('data/imports/field_library_sample.json', '''
[
  {
    "field_id": "L1-001",
    "field_name": "keyword",
    "section": "Core",
    "field_mode": "input",
    "waterfall_level": 1,
    "depends_on": [],
    "execution_policy": "manual_override_allowed",
    "si_objective": "Define primary target keyword.",
    "dp_template": "{{ keyword }}",
    "provider_id": null,
    "model_id": null,
    "modality": "text",
    "temperature": 0,
    "max_tokens": 50,
    "validation_rule_ids": ["val_non_empty"],
    "output_type": "string",
    "is_active": true
  },
  {
    "field_id": "L2-101",
    "field_name": "search_intent",
    "section": "Strategy",
    "field_mode": "derived",
    "waterfall_level": 2,
    "depends_on": ["L1-001","L1-002"],
    "execution_policy": "rerun_on_dependency_change",
    "si_objective": "Classify search intent.",
    "dp_template": "Analyze search intent for '{{ keyword }}' in '{{ location }}'. Return JSON with intent and why.",
    "provider_id": "openai",
    "model_id": "gpt-4o",
    "modality": "text",
    "temperature": 0.1,
    "max_tokens": 400,
    "validation_rule_ids": ["val_json","val_intent_enum"],
    "output_type": "json",
    "is_active": true
  }
]
''')

