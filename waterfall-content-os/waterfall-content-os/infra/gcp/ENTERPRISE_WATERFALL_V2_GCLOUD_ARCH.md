# Enterprise Waterfall v2 / v4.8 — Google Cloud Architecture (`europe-west2`)

Runs the **60-column Enterprise Waterfall v4.8 runner (`seo-waterfall-v2-runner`)**, **5-agent Langfuse prompt-approval flow**, **multi-model council deliberation (11 escalation-eligible columns)**, and **media/video/voiceover generation** inside **Google Cloud (`europe-west2`)**, with the local workspace acting as editor/CI trigger.

> **Freeze-Law Compliance:** Does **NOT** modify, redeploy, or overwrite any of the 11 frozen `legalai-480809` Cloud Run services (including `langfuse-server`). Deploys **isolated SEO Waterfall v2 resources** in the SEO GCP project (e.g., `leadenrich-a2b9d`, region `europe-west2`), routes Vertex AI inference to `VERTEX_PROJECT=legalai-480809-eb863` (`VERTEX_LOCATION=global`, `LLM_PROXY_URL=direct://in-project`), and connects to isolated SEO Langfuse (`seo-langfuse`) via Secret Manager env vars (`SEO_LANGFUSE_HOST`, `SEO_LANGFUSE_PUBLIC_KEY`, `SEO_LANGFUSE_SECRET_KEY`).

## 1. GCP Resource Mapping

| Layer | Local / Legacy | Google Cloud (Production Target) |
|---|---|---|
| **Waterfall DB (236 fields: 60 active + 176 retired, 28 rules, 4 templates, `field_values`)** | Local SQLite / local PG | **Cloud SQL for PostgreSQL** (`costs-and-contracts` in `europe-west2`, mounted at `/cloudsql`, `DATABASE_URL=seo-waterfall-db-dsn:latest`) |
| **Thin 7-Stage Orchestrator (`L1`–`L7`)** | Local Python script | **Cloud Run Service (`seo-waterfall-v2-runner`)** in `europe-west2` (live revision `seo-waterfall-v2-runner-00006-djl` superseding `00005-nzx`, `100%` traffic, `--no-allow-unauthenticated`, scales to `0`, `2` vCPU / `2Gi` RAM / `3600s` timeout) |
| **5-Agent Prompt Approval Flow (`A1`–`A5`)** | Local dry-run / script | `POST /v2/approve-prompts` (`60` active columns; strictly left-to-right `{{row.<dep_id>.<dep_name>}}` DAG refs) |
| **Multi-Model Council (11 escalation-eligible cols)** | Local calls | Cloud Run `seo-waterfall-v2-runner` calling Vertex AI (`VERTEX_PROJECT=legalai-480809-eb863`) + frontier provider keys via **Secret Manager** |
| **Observability & Prompt Governance** | Local logs | Isolated **SEO Langfuse (`seo-langfuse`)** via `LANGFUSE_HOST=SEO_LANGFUSE_HOST:latest`, `LANGFUSE_PUBLIC_KEY=SEO_LANGFUSE_PUBLIC_KEY:latest`, `LANGFUSE_SECRET_KEY=SEO_LANGFUSE_SECRET_KEY:latest` |
| **Durable State & Media Assets** | Local disk | **Cloud Storage** (`gs://<PROJECT_ID>-seo-waterfall-v2-assets/` for `v3-state/` checkpoints/ledger + media; `gs://<PROJECT_ID>-search-silo-briefs/` for research briefs) |
| **CI/CD & Builds** | Local Docker | **Cloud Build** (`infra/gcp/cloudbuild.waterfall-v2.yaml` + `.gcloudignore.waterfall-v2`) running full spec/contract/344-pytest gates before Docker build & deploy (verified green in build `cad1ad06-02dc-45e0-913a-6bd162aaa3b6`) |
| **Scheduled Ops (15m cadence)** | Manual trigger | **Cloud Scheduler (`europe-west2`)**: `GET /v2/provider-circuit-status` (`seo-waterfall-v2-health-15m`), `POST /v2/optimize-routing` (`seo-waterfall-v2-optimize-15m`), `POST /v2/scheduled-self-improve` (`seo-waterfall-v2-self-improve-15m`) |
| **Secrets (13 Secret Manager bindings)** | `.env` | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `QWEN_TOKEN_PLAN_API_KEY`, `QWEN_API_KEY`, `DEEPSEEK_API_KEY`, `MINIMAX_API_KEY`, `ZAI_API_KEY`, `MOONSHOT_API_KEY`, `BYTEPLUS_API_KEY`, `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `DATABASE_URL` |

## 2. Security & Reliability Hardening (W1–W13)

- **IAM-gated ingress (`--no-allow-unauthenticated`):** Unauthenticated requests receive HTTP `403`.
- **Read-only circuit status vs opt-in active probe (W5):** `GET /v2/provider-circuit-status` is strictly read-only (`405` if `?probe=true`). Active provider probes require explicit POST opt-in via `POST /v2/provider-circuit-status` (`confirm_paid_probe=True`) or `POST /v2/provider-circuit-status/probe`.
- **Durable GCS CAS & fail-closed persistence (W1, W3, W4):** Wave checkpoints and `v3-state/human_review_approvals.json` use GCS generation matching (`ifGenerationMatch`), returning `409` on CAS conflict and `503` on GCS read/write errors when durable persistence is required. `POST /v2/approve-human-review` and `POST /v2/pre-publish-gate` verify ledger entries and hashes.
- **Request bounds & runtime defaults (W12, W13):** Oversized `POST` bodies return `413 Payload Too Large`; dynamic analysis dates use current UTC/local date rather than stale constants.

## 3. Cloud Build CI Gates & Execution Flow

1. **Pre-build CI gate (Step 0 in `cloudbuild.waterfall-v2.yaml`):**
   - Runs `build_prompt_approval_flow_spec.py`, `load_enterprise_v2_to_pg.py --dry-run` (`303` UPSERTs), `run_5agent_prompt_approval.py --dry-run`, `patch_and_validate_waterfall_v4_8_spec.py --check-only`, `validate_contracts.py` (`60/60`), `claude_validate_waterfall_spec.py` (`27/27`), runtime `_audit_column_wiring` (`60` columns verified) + `GET /health` check, and the full **`344`-test `pytest` suite** (`waterfall-content-os/waterfall-content-os/tests`).
2. **Seed once (idempotent):** Apply `002_enterprise_v2_schema.sql`, `002_enterprise_v2_seed.sql` (`303` UPSERTs), and `003_excel_batch_and_skeleton_evolution.sql`.
3. **Run content jobs / waves in cloud:** Trigger `seo-waterfall-v2-runner` (`/v2/run-pipeline`, `/v2/jobs/start`, `/v2/jobs/run-wave`) with `{content_type, keyword, location}` across `L1` → `L7`, persisting GCS checkpoints/assets and Langfuse traces.

## 4. Pre-Flight Safety
- Deploy scripts ([`bootstrap_isolated_seo_project.ps1`](bootstrap_isolated_seo_project.ps1) and [`deploy_waterfall_v2_gcloud.ps1`](deploy_waterfall_v2_gcloud.ps1)) default to **`-DryRun`** (requiring `-Execute` to mutate GCP) and block `legalai*` project IDs and frozen V19.6 service names.
- Never print or commit secrets, tokens, or credentials.
- Always confirm target GCP project, region (`europe-west2`), and billing/cost impact before running live deploys.
