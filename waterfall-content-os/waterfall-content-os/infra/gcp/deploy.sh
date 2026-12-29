#!/usr/bin/env bash
set -euo pipefail
PROJECT_ID=${PROJECT_ID:?set PROJECT_ID}
REGION=${REGION:-us-central1}

gcloud run deploy waterfall-api   --image gcr.io/${PROJECT_ID}/api:latest   --region ${REGION}   --platform managed

gcloud run deploy waterfall-admin-ui   --image gcr.io/${PROJECT_ID}/admin-ui:latest   --region ${REGION}   --platform managed

gcloud run deploy waterfall-engine   --image gcr.io/${PROJECT_ID}/engine:latest   --region ${REGION}   --platform managed

gcloud run deploy waterfall-media-worker   --image gcr.io/${PROJECT_ID}/media-worker:latest   --region ${REGION}   --platform managed
