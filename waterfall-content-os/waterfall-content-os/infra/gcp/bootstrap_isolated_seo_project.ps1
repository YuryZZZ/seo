<#
.SYNOPSIS
    100% environment-parameterized bootstrap & deploy script for isolating BOTH
    `seo-waterfall-v2-runner` and `search-silo-*` into a dedicated non-LegalAI SEO GCP project.

.DESCRIPTION
    Enforces strict project isolation:
      - Hard-blocks any `legalai*` project ID and never touches LegalAI Cloud SQL or frozen services.
      - Reads `${GCP_PROJECT}`, `${GCP_REGION}`, `${GCS_ASSETS_BUCKET}`, `${GCS_BRIEF_BUCKET}`,
        and `${DATABASE_URL_SECRET}` from environment variables or explicit parameters.
      - Dry-run by default; pass `-Execute` only after confirming target project and secrets.
#>
[CmdletBinding()]
param(
    [string]$ProjectId = $(if ($env:GCP_PROJECT) { $env:GCP_PROJECT } else { "" }),
    [string]$Region = $(if ($env:GCP_REGION) { $env:GCP_REGION } else { "us-central1" }),
    [string]$AssetsBucket = $(if ($env:GCS_ASSETS_BUCKET) { $env:GCS_ASSETS_BUCKET } else { "" }),
    [string]$BriefBucket = $(if ($env:GCS_BRIEF_BUCKET) { $env:GCS_BRIEF_BUCKET } else { "" }),
    [string]$DatabaseUrlSecret = $(if ($env:DATABASE_URL_SECRET) { $env:DATABASE_URL_SECRET } else { "seo-waterfall-db-dsn" }),
    [string]$WaterfallService = "seo-waterfall-v2-runner",
    [string]$SiloApiService = "search-silo-api",
    [string]$SiloJobName = "search-silo-jobs",
    [switch]$Execute
)

$ErrorActionPreference = "Stop"

if (-not $ProjectId) {
    throw "Set `$env:GCP_PROJECT or pass -ProjectId <TARGET_SEO_GCP_PROJECT>."
}
if ($ProjectId -match '(?i)^legalai') {
    throw "BLOCKED: Target project '$ProjectId' matches 'legalai*'. Choose an isolated non-LegalAI SEO project."
}

if (-not $AssetsBucket) { $AssetsBucket = "${ProjectId}-seo-waterfall-v2-assets" }
if (-not $BriefBucket)  { $BriefBucket  = "${ProjectId}-search-silo-briefs" }

$Commands = @(
    "# 1. Create isolated GCS buckets (Assets + Research Briefs)",
    "gcloud storage buckets create gs://$AssetsBucket --project=$ProjectId --location=$Region --uniform-bucket-level-access --quiet",
    "gcloud storage buckets create gs://$BriefBucket --project=$ProjectId --location=$Region --uniform-bucket-level-access --quiet",
    "# 2. Create Artifact Registry repositories",
    "gcloud artifacts repositories create seo-waterfall --repository-format=docker --location=$Region --project=$ProjectId --quiet",
    "gcloud artifacts repositories create search-silo --repository-format=docker --location=$Region --project=$ProjectId --quiet",
    "# 3. Build & deploy seo-waterfall-v2-runner (with DATABASE_URL secret binding & isolated buckets)",
    "gcloud builds submit --project=$ProjectId --config=waterfall-content-os/waterfall-content-os/infra/gcp/cloudbuild.waterfall-v2.yaml --ignore-file=waterfall-content-os/waterfall-content-os/infra/gcp/.gcloudignore.waterfall-v2 --substitutions=`"_REGION=$Region,_SERVICE_NAME=$WaterfallService,_TAG=v4-8-9`"",
    "gcloud run services update $WaterfallService --project=$ProjectId --region=$Region --update-env-vars=`"GCP_PROJECT=$ProjectId,GCS_ASSETS_BUCKET=$AssetsBucket,GCS_BRIEF_BUCKET=$BriefBucket`" --update-secrets=`"DATABASE_URL=${DatabaseUrlSecret}:latest`" --quiet",
    "# 4. Build & deploy search-silo-jobs + search-silo-api wired to gs://$BriefBucket",
    "gcloud builds submit ./search-silo --tag=${Region}-docker.pkg.dev/${ProjectId}/search-silo/jobs:latest --project=$ProjectId --quiet",
    "gcloud run jobs deploy $SiloJobName --image=${Region}-docker.pkg.dev/${ProjectId}/search-silo/jobs:latest --project=$ProjectId --region=$Region --set-env-vars=`"GCP_PROJECT=$ProjectId,VERTEX_PROJECT=$ProjectId,VERTEX_LOCATION=global,GEMINI_SEARCH_MODEL=gemini-3.8-flash,GCS_BRIEF_BUCKET=$BriefBucket`" --set-secrets=`"SEARCH_SILO_DB=${DatabaseUrlSecret}:latest`" --task-timeout=900 --max-retries=0 --quiet",
    "gcloud run deploy $SiloApiService --image=${Region}-docker.pkg.dev/${ProjectId}/search-silo/jobs:latest --project=$ProjectId --region=$Region --allow-unauthenticated --command=uvicorn --args=`"search_silo.api:app,--host,0.0.0.0,--port,8080`" --set-env-vars=`"GCP_PROJECT=$ProjectId,VERTEX_PROJECT=$ProjectId,VERTEX_LOCATION=global,GEMINI_SEARCH_MODEL=gemini-3.8-flash,GCS_BRIEF_BUCKET=$BriefBucket`" --set-secrets=`"SEARCH_SILO_DB=${DatabaseUrlSecret}:latest`" --quiet"
)

if (-not $Execute) {
    Write-Host "=== [DRY RUN] Isolated SEO Project Bootstrap Plan ($ProjectId / $Region) ===" -ForegroundColor Cyan
    $Commands | ForEach-Object { Write-Host "  $_" }
    Write-Host "`nPass -Execute after provisioning $DatabaseUrlSecret and LLM proxy secrets in '$ProjectId'." -ForegroundColor Yellow
    exit 0
}

foreach ($Cmd in $Commands) {
    if ($Cmd.StartsWith("#")) {
        Write-Host "`n$Cmd" -ForegroundColor Cyan
        continue
    }
    Write-Host "Running: $Cmd" -ForegroundColor Green
    Invoke-Expression $Cmd
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
