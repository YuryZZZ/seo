# Waterfall Content OS

> **LEGACY / NOT FOR PUBLIC EXPOSURE — SUPERSEDED BY PYTHON 60-COLUMN CLOUD RUN RUNTIME (`seo-waterfall-v2-runner`)**
>
> The Node.js / TypeScript scaffold documented below (`apps/api`, `apps/admin-ui`, `apps/engine`, `packages/db`, and the legacy 192-field `local_service` seed / `data/imports/complete_waterfall_field_library.json`) is a **LEGACY / REFERENCE** local scaffold (stale 192-field schema; does not implement the production 60-column spec). `apps/api/src/app.ts` restricts CORS via `ALLOWED_ORIGINS` (defaulting to localhost dev origins `http://localhost:3000`, `http://127.0.0.1:3000`, `http://localhost:5173`, `http://127.0.0.1:5173`) and enforces fail-closed `WATERFALL_API_TOKEN` bearer authentication (`crypto.timingSafeEqual`) on all non-`/health` routes (returning `503` if unset, `401` if missing or invalid).
>
> Production workloads use the **Python 60-column Enterprise Waterfall v2/v4.8 Cloud Run runtime (`seo-waterfall-v2-runner`, `europe-west2`, live revision `seo-waterfall-v2-runner-00024-2n2` at `100%` traffic)**:
> - Cloud Run HTTP runtime (IAM-authenticated, `--no-allow-unauthenticated`, `VERTEX_PROJECT=legalai-480809-eb863`, `VERTEX_LOCATION=global`, `LLM_PROXY_URL=direct://in-project`): `scripts/waterfall_v2_cloudrun_server.py`
> - W1–W13 server hardening: generation-matched GCS checkpoints & human-review approval ledger (`409` on CAS conflict, `503` on GCS failure), fail-closed `POST /v2/approve-human-review` and `POST /v2/pre-publish-gate`, bounded POST body limit (`413`), and read-only `GET /v2/provider-circuit-status` (`405` if `?probe=true`) vs explicit opt-in `POST /v2/provider-circuit-status` (`confirm_paid_probe=True`) / `POST /v2/provider-circuit-status/probe`
> - 7-stage Python execution engine (`L1`–`L7`): `scripts/run_enterprise_waterfall_7stage.py`
> - Stateless Cloud Run Job wave driver: `scripts/run_wave_orchestrator_job.py`
> - PostgreSQL v2 loader & SQL seed generator: `scripts/load_enterprise_v2_to_pg.py` (`packages/db/migrations/002_enterprise_v2_schema.sql`, `002_enterprise_v2_seed.sql`, `003_excel_batch_and_skeleton_evolution.sql` — `303` UPSERTs, `28` validation rules, `4` templates)
> - Current 60-column spec & templates: `data/imports/enterprise_v2/field_library_v2.json` (`236` entries: `60` active v3/v4.8 columns + `176` retired legacy v1 columns, `11` escalation-eligible council columns), `data/imports/enterprise_v2/full_v3_clean_60col_production_spec.json`, and `data/imports/enterprise_v2/content_type_templates_v2.json` (`landing_page_sales`, `main_service_page`, `informational_blog`, `technical_deep_dive`)
> - Cloud Build & bootstrap (`europe-west2`): `infra/gcp/cloudbuild.waterfall-v2.yaml` (with `infra/gcp/.gcloudignore.waterfall-v2`) and `infra/gcp/bootstrap_isolated_seo_project.ps1`
> - CI validation & tests: full suite `python -m pytest tests -v` (`380` passing tests, including `test_enterprise_waterfall_v2.py`, `test_five_model_council.py`, `test_infra_and_build_gates.py`, `test_waterfall_server_hardening.py`, `test_contract_enforcement.py`, `test_wave_and_excel_security.py`, `test_research_brief_freshness.py`), `pnpm v2:validate-seed` (`python scripts/load_enterprise_v2_to_pg.py --dry-run`), plus parent-repo validators `../../scripts/patch_and_validate_waterfall_v4_8_spec.py --check-only`, `../../waterfall-contracts/scripts/validate_contracts.py` (`60/60`), and `../../scripts/claude_validate_waterfall_spec.py` (`27/27`)
> - Runtime contract policy (hybrid): production input contracts gate required research-brief / user-input reads in live stages and a mismatched brief keyword or site is rejected; rich field-library prompts and the Langfuse evolved-prompt loop remain. Five-agent prompt approval is advisory, not a generation gate.
> - Research-brief freshness (TASK-124): `research_brief.generated_at` is surfaced in `research_brief_meta.freshness` and the `run_pipeline` result as `FRESH` / `STALE` / `UNKNOWN` / `FUTURE` with age in days. Research-gated columns return `INSUFFICIENT_DATA: research_brief stale: ...` when the brief is older than `WATERFALL_RESEARCH_BRIEF_MAX_AGE_DAYS` (default `30`); absent/malformed timestamps stay `UNKNOWN` and do not block, and `WATERFALL_ALLOW_STALE_RESEARCH_BRIEF=true` is the explicit bypass (metadata still reports stale). The deterministic L1-902 update-window tag is grounded in the brief generation date when present (fallback: runtime `analysis_date`) and records `analysis_date_source`.
> - Prompt layers (hybrid, deliberate): the runtime prompt source is `data/imports/enterprise_v2/field_library_v2.json` (rich field-library prompts plus the Langfuse evolved-prompt read path); the production spec (`full_v3_clean_60col_production_spec.json` / `full_enterprise_waterfall_v4_8_audit_clean.json`) is the `input_contract` / `output_contract` gating layer. The two layers are intentionally distinct (all 60 active prompts differ) and must not be equalized; the strict contract-shaped prompt/output migration remains deferred by the owner's hybrid decision.
> - Deployment status: the current tree (`380` passing tests) contains that hybrid runtime plus the freshness/L1-902 changes; the last live revision is `seo-waterfall-v2-runner-00024-2n2`. The 2026-12-29 deployment attempt failed during source upload because the GCP billing account was delinquent; re-check at 22:30 UTC confirmed the linked account is still closed (`open=False`) while Cloud Scheduler returns `BILLING_DISABLED`; see `../../docs/CURRENT_STATUS.md` for the current recovery status.
>
> Do **not** deploy `apps/api` to a public network or use the legacy 192-field `local_service` seeds for production runs.

A local-first, Postgres-backed, dependency-driven content operating system for SEO/GEO content generation, experimentation, media prompt generation, and deployment to Google Cloud later.

This repository is designed so a human developer or a coding model can continue development with minimal ambiguity.

## What this repo contains

- **Admin UI**: React + AG Grid style control plane for fields, models, jobs, graphs, and experiments.
- **API**: Fastify REST API for configuration, jobs, graph inspection, and experiments.
- **Engine**: LangGraph-style waterfall executor implemented as a resilient DAG runner over `field_library.depends_on`.
  It now supports grouped execution packs for small sibling fields, so one structured model call can populate multiple downstream fields at once.
- **Media worker**: Async image/video processing worker.
- **Experiment runner**: Background service that consumes `experiment_runs`, computes starter scorecards, and updates experiment status.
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
│   ├── media-worker/    # Async media worker
│   └── experiment-runner/ # Experiment execution worker
├── packages/
│   ├── db/              # SQL schema, legacy seeds.sql, v2 migrations, DB helpers
│   ├── validators/      # Validation engine
│   ├── prompt-renderer/ # Nunjucks renderer
│   ├── field-compiler/  # DAG compiler/topo sort
│   └── shared-types/    # Shared TypeScript types
├── scripts/             # Primary Python Cloud Run runtime (`seo-waterfall-v2-runner`), 7-stage engine & v2 loader
├── tests/               # Python pytest suite + Node/TS scaffold tests
├── infra/
│   ├── docker/
│   ├── scripts/
│   └── gcp/
├── docs/
└── data/
    └── imports/enterprise_v2/ # Production 60-col spec & field_library_v2.json (236 entries)
```

## Quick start

### 1. Prerequisites
- Node.js 20+
- pnpm 8+
- Docker + Docker Compose
- PostgreSQL client tools optional

### 2. Environment
Copy `.env.example` to `.env.local` and set the keys you have (including `WATERFALL_API_TOKEN` for `apps/api` fail-closed bearer authentication and optional comma-separated `ALLOWED_ORIGINS` for localhost CORS allowlisting).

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

### 5. Create and run a job (Legacy `local_service` 192-field scaffold only)

```bash
curl -X POST http://localhost:4000/api/jobs \
  -H 'Authorization: Bearer YOUR_WATERFALL_API_TOKEN' \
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

Production work starts with the **60-column Python runtime**, not the legacy Node/TS
scaffold below:
- `README.md` (production section)
- `../../docs/CURRENT_STATUS.md`
- `../../docs/tasks/REVIEW_2026-12-28_waterfall-and-search-silo.md`
- `../../docs/tasks/CLAUDE_CONTRACTS_HANDOFF.md`
- `../../waterfall-contracts/README.md`
- `../../waterfall-contracts/CONTRACT_FORMAT.md`
- `infra/gcp/ENTERPRISE_WATERFALL_V2_GCLOUD_ARCH.md`
- `scripts/waterfall_v2_cloudrun_server.py`
- `scripts/run_enterprise_waterfall_7stage.py`
- `scripts/run_wave_orchestrator_job.py`
- `scripts/load_enterprise_v2_to_pg.py`
- `data/imports/enterprise_v2/field_library_v2.json`
- `data/imports/enterprise_v2/full_v3_clean_60col_production_spec.json`

Then ask for one bounded production task at a time, such as:
- "Add a contract-required research-input gate test"
- "Fix a stage-report or Ledger verification regression"
- "Improve a Langfuse prompt-evolution route without changing the contract policy"
- "Add a Cloud Run readiness check for a documented endpoint"

## Legacy Node/TS scaffold references (superseded)

The following references describe the legacy Node/TS scaffold and are not the production
runbook. They remain for historical maintenance only.

### Service boundaries

See `docs/SERVICE_BOUNDARIES.md`.

### UI screens

See `docs/UI_SCREENS.md`.

### DB ownership

See `docs/DB_OWNERSHIP.md`.

### Experiment workflow

See `docs/EXPERIMENT_WORKFLOW.md`.

### Legacy field and template references

- `docs/FIELD_LIBRARY_FULL_MAP.md`
- `docs/TEMPLATE_CATALOG.md`
- `data/imports/README.md`
- `data/fixtures/README.md`

## Field library and templates

See:

- `data/imports/enterprise_v2/README.md`
- `data/imports/enterprise_v2/content_blueprints/README.md`
- `data/imports/enterprise_v2/media_voice_studio/README.md`
- `../../waterfall-contracts/README.md`

Current repository state includes:

- **Production Enterprise Waterfall v2/v4.8 stack**: 60 active columns across 4 templates (`landing_page_sales`, `main_service_page`, `informational_blog`, `technical_deep_dive`) in `data/imports/enterprise_v2/field_library_v2.json` (236 total entries: 60 active + 176 retired legacy columns), executed by `scripts/waterfall_v2_cloudrun_server.py` (`seo-waterfall-v2-runner`) and `scripts/run_enterprise_waterfall_7stage.py`, and seeded to PostgreSQL via `scripts/load_enterprise_v2_to_pg.py` (`packages/db/migrations/002_enterprise_v2_*.sql`).
- **Legacy Node/TS scaffold**: a generated `local_service` template with 192 declared fields in `data/imports/complete_waterfall_field_library.json` and `packages/db/seeds.sql`, plus secondary legacy templates (`publish-core`, `media-pack`, `repurpose-pack`, `audit-pack`, `city-page`, `emergency-page`, `comparison-page`, `FAQ-hub`, and `review-page` workflows), reusable example payloads in `examples/` and `data/fixtures/`, and reproducible legacy library generation via `python scripts/generate_local_service_library.py`.

## Local Docker setup

See `infra/docker/docker-compose.yml`.

## Local smoke validation

Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File infra/scripts/smoke_local.ps1
```

Or run the cross-platform CI smoke:

```bash
pnpm smoke:ci
```

The smoke script does the following on a temporary local PostgreSQL container:

- applies schema
- applies seeds
- imports the current field library JSON
- starts the API, engine, and experiment runner in stub mode
- compiles the `local_service` template
- creates and waits on a job
- creates and waits on an experiment run

Latest smoke result is written to:

- `../planning/WATERFALL_OS_SMOKE_RESULT.json` (relative to `waterfall-content-os/waterfall-content-os/`)
- service logs: `../planning/smoke_logs`

CI smoke writes:

- `../planning/WATERFALL_OS_SMOKE_CI_RESULT.json`
- service logs: `../planning/smoke_logs_ci`

## Field library integrity

Run after legacy DB init/seed/import (`pnpm db:init`, `pnpm db:seed`, `pnpm db:import-full-field-library`):

```powershell
pnpm db:validate-field-library
```

This writes:

- `../planning/FIELD_LIBRARY_INTEGRITY_REPORT.json`
- `../planning/FIELD_LIBRARY_INTEGRITY_REPORT.md`

Current expectation:

- **Legacy Node/TS scaffold**: `local_service` template integrity should pass (192 active fields across 10 legacy templates when `complete_waterfall_field_library.json` is imported).
- **Production 60-column spec**: validate with `pnpm v2:validate-seed` (`python scripts/load_enterprise_v2_to_pg.py --dry-run`) and `python -m pytest tests -v` (`380` passing tests across `tests/`; `60` active columns and `176` retired columns in `field_library_v2.json`, `4` templates in `content_type_templates_v2.json`).

## GCP deployment map

See `docs/GCP_DEPLOYMENT_MAP.md` and `infra/gcp/`.

## Important notes

- **Active production runtime**: `scripts/waterfall_v2_cloudrun_server.py` (60-column Enterprise Waterfall v4.8 spec on Cloud Run in `europe-west2`, live revision `seo-waterfall-v2-runner-00024-2n2`, `--no-allow-unauthenticated`, `VERTEX_PROJECT=legalai-480809-eb863`, W1–W13 security hardening with read-only `GET /v2/provider-circuit-status` and opt-in `POST /v2/provider-circuit-status/probe`).
- **Legacy Node/TS scaffold**: `apps/*`, `packages/*`, and the 192-field `local_service` seed are a **working legacy starter implementation** and are not exposed in production.
- The direct SQL seed remains intentionally small and demonstrative for the legacy Node/TS scaffold. The generated JSON import (`complete_waterfall_field_library.json`) is the legacy local-service contract.
- The legacy UI is scaffolded for local development only, not yet polished or deployed.
- Video generation is asynchronous by design.
- The legacy experiment runner currently ships with a starter local scorecard pipeline; replace the placeholder scoring logic with your full evaluation stack if using the legacy Node/TS path.
