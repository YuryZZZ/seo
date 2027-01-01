<#
.SYNOPSIS
    Builds and deploys Search Silo API (`search-silo-api`) and updates the
    Cloud SQL seed job (`search-silo-seed`) in GCP project `redbuilt-websites`.
.DESCRIPTION
    Zero hardcoded secrets. Reads all secrets from Google Secret Manager in
    `redbuilt-websites` (`seo-silo-db-dsn`, `seo-silo-api-token`,
    `seo-silo-vault-key`, `seo-silo-session-secret`, `seo-silo-sites-config`).
    Wires Cloud Run to Private VPC `websites` / subnet `websites-run` and
    Cloud SQL PostgreSQL 16 instance `redbuilt-websites:europe-west2:websites`
    (database `search_silo`).
#>
param(
    [string]$ProjectId = "redbuilt-websites",
    [string]$Region = "europe-west2",
    [string]$ServiceName = "search-silo-api",
    [string]$SeedJobName = "search-silo-seed",
    [string]$ServiceAccount = "costs-and-contracts@redbuilt-websites.iam.gserviceaccount.com",
    [string]$CloudSqlInstance = "redbuilt-websites:europe-west2:websites",
    [string]$VpcNetwork = "websites",
    [string]$VpcSubnet = "websites-run",
    [string]$ImageTag = "europe-west2-docker.pkg.dev/redbuilt-websites/costs-and-contracts/search-silo:latest",
    [string]$CorsOrigins = "https://costs-and-contracts-ibqp4epapq-nw.a.run.app,https://www.costsandcontracts.co.uk,https://costsandcontracts.co.uk",
    [string]$PublicBaseUrl = "https://search-silo-api-236059093063.europe-west2.run.app",
    [string]$BriefsPrefix = "gs://redbuilt-websites-search-silo/costs-and-contracts/",
    [switch]$SkipBuild,
    [switch]$RunSeed
)

$ErrorActionPreference = "Stop"
$env:CLOUDSDK_METRICS_REQUEST_ATTRIBUTION = "agent-skills/1.0 (skill:gcloud; plugin:google-cloud-developer)"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $SkipBuild) {
    Write-Host "Building and pushing $ImageTag via Cloud Build..." -ForegroundColor Cyan
    gcloud builds submit $scriptDir `
        --tag=$ImageTag `
        --project=$ProjectId `
        --region=$Region `
        --quiet
    if ($LASTEXITCODE -ne 0) { throw "Cloud Build failed." }
}

Write-Host "Deploying Cloud Run service [$ServiceName] in [$ProjectId/$Region]..." -ForegroundColor Cyan
gcloud run deploy $ServiceName `
    --image=$ImageTag `
    --region=$Region `
    --project=$ProjectId `
    --service-account=$ServiceAccount `
    --allow-unauthenticated `
    --memory=1Gi `
    --timeout=300 `
    --network=$VpcNetwork `
    --subnet=$VpcSubnet `
    --vpc-egress=private-ranges-only `
    --set-cloudsql-instances=$CloudSqlInstance `
    --set-env-vars="^|^GCP_PROJECT=$ProjectId|VERTEX_PROJECT=$ProjectId|VERTEX_LOCATION=global|SEARCH_SILO_ENV=production|PUBLIC_BASE_URL=$PublicBaseUrl|SEARCH_SILO_BRIEFS_PREFIX=$BriefsPrefix|SEARCH_SILO_CORS_ORIGINS=$CorsOrigins" `
    --set-secrets="SEARCH_SILO_DB=seo-silo-db-dsn:latest,SEARCH_SILO_API_TOKEN=seo-silo-api-token:latest,VAULT_ENCRYPTION_KEY=seo-silo-vault-key:latest,SESSION_SECRET_KEY=seo-silo-session-secret:latest,/config/sites.json=seo-silo-sites-config:latest" `
    --command="uvicorn" `
    --args="search_silo.api:app,--host,0.0.0.0,--port,8080" `
    --quiet
if ($LASTEXITCODE -ne 0) { throw "Cloud Run deploy failed." }

Write-Host "Updating Cloud Run job [$SeedJobName] image to $ImageTag..." -ForegroundColor Cyan
gcloud run jobs update $SeedJobName `
    --image=$ImageTag `
    --region=$Region `
    --project=$ProjectId `
    --quiet
if ($LASTEXITCODE -ne 0) { throw "Cloud Run job update failed." }

if ($RunSeed) {
    Write-Host "Executing Cloud Run seed job [$SeedJobName]..." -ForegroundColor Cyan
    gcloud run jobs execute $SeedJobName `
        --region=$Region `
        --project=$ProjectId `
        --wait `
        --quiet
    if ($LASTEXITCODE -ne 0) { throw "Cloud Run seed job execution failed." }
}

$serviceUrl = gcloud run services describe $ServiceName `
    --region=$Region `
    --project=$ProjectId `
    --format="value(status.url)" `
    --quiet

Write-Host "Deployed [$ServiceName] successfully: $serviceUrl" -ForegroundColor Green
