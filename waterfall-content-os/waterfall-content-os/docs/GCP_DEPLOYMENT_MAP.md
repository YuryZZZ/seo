# GCP Deployment Map

## Local to GCP mapping
- Postgres -> Cloud SQL for PostgreSQL
- api -> Cloud Run service
- admin-ui -> Cloud Run service or static hosting
- engine -> Cloud Run job or service
- media-worker -> Cloud Run service
- experiment-runner -> Cloud Run service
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
9. Deploy experiment-runner.
