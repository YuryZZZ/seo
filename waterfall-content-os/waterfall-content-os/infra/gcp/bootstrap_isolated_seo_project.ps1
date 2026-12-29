<#
.SYNOPSIS
    100% environment-parameterized bootstrap & deploy script for isolating
    `seo-waterfall-v2-runner` (and optionally `search-silo-*` via `search-silo/deploy-leadenrich.ps1`)
    into a dedicated non-LegalAI SEO GCP project.

.DESCRIPTION
    Enforces strict project isolation:
      - Hard-blocks any `legalai*` project ID and frozen V19.6 / LegalAI service names.
      - Reads `${GCP_PROJECT}`, `${GCP_REGION}`, `${GCS_ASSETS_BUCKET}`, `${GCS_BRIEF_BUCKET}`,
        `${DATABASE_URL_SECRET}`, and `${WATERFALL_IMAGE_TAG}` from environment variables or explicit parameters.
      - Bootstraps isolated GCS buckets (`AssetsBucket`, `BriefBucket`) and Artifact Registry repos
        (`seo-waterfall`, `search-silo`), then builds & deploys `seo-waterfall-v2-runner` via
        `cloudbuild.waterfall-v2.yaml` in `$Region` (canonical default `europe-west2`).
      - When `-DeploySearchSilo` is passed, invokes `search-silo/deploy-leadenrich.ps1` with the
        same isolated `$ProjectId`, `$Region`, `$CloudSqlInstance`, and `$BriefBucket` (passing
        `-DryRun` unless `-Execute` is set).
      - Dry-run by default; pass `-Execute` only after confirming target project and secrets.
#>
[CmdletBinding()]
param(
    [string]$ProjectId = $(if ($env:GCP_PROJECT) { $env:GCP_PROJECT } else { "" }),
    [string]$Region = $(if ($env:GCP_REGION) { $env:GCP_REGION } else { "europe-west2" }),
    [string]$CloudSqlInstance = $(if ($env:CLOUD_SQL_INSTANCE) { $env:CLOUD_SQL_INSTANCE } else { "costs-and-contracts" }),
    [string]$AssetsBucket = $(if ($env:GCS_ASSETS_BUCKET) { $env:GCS_ASSETS_BUCKET } else { "" }),
    [string]$BriefBucket = $(if ($env:GCS_BRIEF_BUCKET) { $env:GCS_BRIEF_BUCKET } else { "" }),
    [string]$DatabaseUrlSecret = $(if ($env:DATABASE_URL_SECRET) { $env:DATABASE_URL_SECRET } else { "seo-waterfall-db-dsn" }),
    [string]$WaterfallService = "seo-waterfall-v2-runner",
    [string]$Tag = $(if ($env:WATERFALL_IMAGE_TAG) { $env:WATERFALL_IMAGE_TAG } else { "v4-8-12" }),
    [switch]$DeploySearchSilo,
    [switch]$DeploySiloApi,
    [string]$SiloSitesConfig = "search-silo/sites.json",
    [string]$LangflowUrl = $(if ($env:LANGFLOW_URL) { $env:LANGFLOW_URL } else { "" }),
    [string]$FastapiLlmUrl = $(if ($env:STATELESS_LLM_PROXY_URL) { $env:STATELESS_LLM_PROXY_URL } else { "" }),
    [string]$PublicBaseUrl = $(if ($env:PUBLIC_BASE_URL) { $env:PUBLIC_BASE_URL } else { "" }),
    [string]$DefaultLangflowFlowId = $(if ($env:DEFAULT_LANGFLOW_FLOW_ID) { $env:DEFAULT_LANGFLOW_FLOW_ID } else { "" }),
    [string]$AllowedGoogleEmails = $(if ($env:ALLOWED_GOOGLE_EMAILS) { $env:ALLOWED_GOOGLE_EMAILS } else { "" }),
    [switch]$Execute
)

$ErrorActionPreference = "Stop"

if (-not $ProjectId) {
    throw "Set `$env:GCP_PROJECT or pass -ProjectId <TARGET_SEO_GCP_PROJECT>."
}
if ($ProjectId -match '(?i)^legalai') {
    throw "BLOCKED: Target project '$ProjectId' matches 'legalai*'. Choose an isolated non-LegalAI SEO project."
}
$FrozenServices = @(
    "legalai-sft-direct", "lakf-bridge", "api-gateway", "docworks-ai",
    "docworks-api-gateway", "docworks-editor-backend", "docworks-orchestrator",
    "lakf-mcp", "lakf-forensics", "lakf-intelligence", "langfuse-server"
)
if ($FrozenServices -contains $WaterfallService) {
    throw "BLOCKED: '$WaterfallService' is a frozen V19.6 service name. Choose an isolated service name."
}

$DefaultAssetsBucket = "${ProjectId}-seo-waterfall-v2-assets"
$DefaultBriefBucket  = "${ProjectId}-search-silo-briefs"
if (-not $AssetsBucket) { $AssetsBucket = $DefaultAssetsBucket }
if (-not $BriefBucket)  { $BriefBucket  = $DefaultBriefBucket }

$Commands = @(
    "# 1. Create isolated GCS buckets (Assets + Research Briefs)",
    "gcloud storage buckets describe gs://$AssetsBucket --project=$ProjectId --quiet 2>`$null; if (`$LASTEXITCODE -ne 0) { gcloud storage buckets create gs://$AssetsBucket --project=$ProjectId --location=$Region --uniform-bucket-level-access --quiet }",
    "gcloud storage buckets describe gs://$BriefBucket --project=$ProjectId --quiet 2>`$null; if (`$LASTEXITCODE -ne 0) { gcloud storage buckets create gs://$BriefBucket --project=$ProjectId --location=$Region --uniform-bucket-level-access --quiet }",
    "# 2. Ensure Artifact Registry repositories exist",
    "gcloud artifacts repositories describe seo-waterfall --location=$Region --project=$ProjectId --quiet 2>`$null; if (`$LASTEXITCODE -ne 0) { gcloud artifacts repositories create seo-waterfall --repository-format=docker --location=$Region --project=$ProjectId --quiet }",
    "gcloud artifacts repositories describe search-silo --location=$Region --project=$ProjectId --quiet 2>`$null; if (`$LASTEXITCODE -ne 0) { gcloud artifacts repositories create search-silo --repository-format=docker --location=$Region --project=$ProjectId --quiet }",
    "# 3. Build & deploy $WaterfallService (Cloud SQL $DatabaseUrlSecret + isolated buckets)",
    "gcloud builds submit --project=$ProjectId --config=waterfall-content-os/waterfall-content-os/infra/gcp/cloudbuild.waterfall-v2.yaml --ignore-file=waterfall-content-os/waterfall-content-os/infra/gcp/.gcloudignore.waterfall-v2 --substitutions=`"_REGION=$Region,_SERVICE_NAME=$WaterfallService,_CLOUDSQL_INSTANCE=$CloudSqlInstance,_DATABASE_URL_SECRET=$DatabaseUrlSecret,_TAG=$Tag`""
)

if (($AssetsBucket -ne $DefaultAssetsBucket) -or ($BriefBucket -ne $DefaultBriefBucket)) {
    $Commands += "# 3b. Override GCS bucket env vars on $WaterfallService to match explicit bucket parameters"
    $Commands += "gcloud run services update $WaterfallService --region=$Region --project=$ProjectId --update-env-vars=GCS_ASSETS_BUCKET=$AssetsBucket,GCS_BRIEF_BUCKET=$BriefBucket --quiet"
}

$SiloScript = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot "..\..\..\..\search-silo\deploy-leadenrich.ps1"))
$SiloArgs = @{
    Project        = $ProjectId
    Region         = $Region
    SqlInstance    = $CloudSqlInstance
    GcsBriefBucket = $BriefBucket
    SitesConfig    = $SiloSitesConfig
}
if ($LangflowUrl)           { $SiloArgs["LangflowUrl"] = $LangflowUrl }
if ($FastapiLlmUrl)         { $SiloArgs["FastapiLlmUrl"] = $FastapiLlmUrl }
if ($PublicBaseUrl)         { $SiloArgs["PublicBaseUrl"] = $PublicBaseUrl }
if ($DefaultLangflowFlowId) { $SiloArgs["DefaultLangflowFlowId"] = $DefaultLangflowFlowId }
if ($AllowedGoogleEmails)   { $SiloArgs["AllowedGoogleEmails"] = $AllowedGoogleEmails }
if ($DeploySiloApi)         { $SiloArgs["DeployApi"] = $true }
if (-not $Execute)          { $SiloArgs["DryRun"] = $true }

$SiloFollowUp = "pwsh -File search-silo/deploy-leadenrich.ps1 -Project $ProjectId -Region $Region -SqlInstance $CloudSqlInstance -GcsBriefBucket $BriefBucket -SitesConfig $SiloSitesConfig -DeployApi"

if (-not $Execute) {
    Write-Host "=== [DRY RUN] Isolated SEO Project Bootstrap Plan ($ProjectId / $Region) ===" -ForegroundColor Cyan
    $Commands | ForEach-Object { Write-Host "  $_" }
    if ($DeploySearchSilo) {
        Write-Host "`n# 4. Invoke search-silo/deploy-leadenrich.ps1 (-DryRun):" -ForegroundColor Cyan
        & $SiloScript @SiloArgs
    } else {
        Write-Host "`nNote: pass -DeploySearchSilo to also deploy search-silo, or run separately:" -ForegroundColor Cyan
        Write-Host "  $SiloFollowUp"
    }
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

if ($DeploySearchSilo) {
    Write-Host "`n# 4. Deploying search-silo via $SiloScript" -ForegroundColor Cyan
    & $SiloScript @SiloArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
    Write-Host "`nWaterfall bootstrap complete in $Region. Deploy search-silo separately via:" -ForegroundColor Yellow
    Write-Host "  $SiloFollowUp"
}
