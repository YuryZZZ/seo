<#
.SYNOPSIS
    Build and deploy search-silo (Cloud Run Job + API Service + Cloud Scheduler) to GCP project leadenrich-a2b9d.
.DESCRIPTION
    Targets leadenrich-a2b9d in europe-west2, mounts existing Secret Manager keys,
    connects to Cloud SQL Postgres (costs-and-contracts / database search_silo),
    and schedules the job (default: every 15 minutes, or pass -Schedule "0 6 * * *").
.EXAMPLE
    .\deploy-leadenrich.ps1 -SitesConfig .\sites.json -Schedule "*/15 * * * *"
#>
[CmdletBinding()]
param(
    [string]$Project = $(if ($env:GCP_PROJECT) { $env:GCP_PROJECT } else { "" }),
    [string]$Region = $(if ($env:GCP_REGION) { $env:GCP_REGION } else { "europe-west2" }),
    [string]$SqlInstance = $(if ($env:CLOUD_SQL_INSTANCE) { $env:CLOUD_SQL_INSTANCE } else { "" }),
    [string]$DbName = $(if ($env:SEARCH_SILO_DB_NAME) { $env:SEARCH_SILO_DB_NAME } else { "search_silo" }),
    [string]$SitesConfig = ".\sites.json",
    [string]$Schedule = "15 5 * * *",
    [string]$QueuePollSchedule = "*/15 * * * *",
    [string]$DefaultLangflowFlowId = $(if ($env:DEFAULT_LANGFLOW_FLOW_ID) { $env:DEFAULT_LANGFLOW_FLOW_ID } else { "" }),
    [string]$AllowedGoogleEmails = $(if ($env:ALLOWED_GOOGLE_EMAILS) { $env:ALLOWED_GOOGLE_EMAILS } else { "" }),
    [switch]$DeployApi,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if (-not $Project) {
    throw "Set `$env:GCP_PROJECT or pass -Project explicitly (no hardcoded project ID)."
}
if (-not $SqlInstance) {
    throw "Set `$env:CLOUD_SQL_INSTANCE or pass -SqlInstance explicitly."
}

if (-not (Test-Path $SitesConfig)) {
    throw "Sites config not found at '$SitesConfig'. Copy sites.example.json to sites.json and configure your domain(s) first."
}

$Repo = "search-silo"
$Image = "$Region-docker.pkg.dev/$Project/$Repo/jobs:latest"
$SqlConnection = "${Project}:${Region}:${SqlInstance}"

Write-Host "=== search-silo deploy plan ===" -ForegroundColor Cyan
Write-Host "Project       : $Project"
Write-Host "Region        : $Region"
Write-Host "Image         : $Image"
Write-Host "Cloud SQL     : $SqlConnection (db: $DbName)"
Write-Host "Sites config  : $SitesConfig"
Write-Host "Schedule      : $Schedule"
Write-Host "Deploy API    : $DeployApi"

if ($DryRun) {
    Write-Host "[DryRun] Exiting before mutating GCP resources." -ForegroundColor Yellow
    exit 0
}

# 1. Ensure Artifact Registry repo exists
$repoExists = gcloud artifacts repositories describe $Repo --location=$Region --project=$Project --format="value(name)" 2>$null
if (-not $repoExists) {
    gcloud artifacts repositories create $Repo --repository-format=docker --location=$Region --project=$Project --quiet
}

# 2. Ensure search_silo database exists in Cloud SQL
$dbExists = gcloud sql databases list --instance=$SqlInstance --project=$Project --filter="name=$DbName" --format="value(name)" --quiet
if (-not $dbExists) {
    gcloud sql databases create $DbName --instance=$SqlInstance --project=$Project --quiet
}

# 3. Upload sites.json to Secret Manager
$sitesSecret = "seo-silo-sites-config"
$secretExists = gcloud secrets describe $sitesSecret --project=$Project --format="value(name)" 2>$null
if (-not $secretExists) {
    gcloud secrets create $sitesSecret --replication-policy=automatic --project=$Project --quiet
}
gcloud secrets versions add $sitesSecret --data-file=$SitesConfig --project=$Project --quiet

# 4. Build and push container image
gcloud builds submit --tag $Image --project=$Project --quiet

# 5. Secret bindings (auto-detect every SEO + Langfuse secret present in leadenrich-a2b9d)
$existingSecrets = @(gcloud secrets list --project=$Project --format="value(name.basename())" --quiet)
$secretCandidates = [ordered]@{
    "BRAVE_SEARCH_API_KEY"        = @("BRAVE_API_KEY", "brave-search-api-key")
    "GOOGLE_API_KEY"              = @("seo-silo-google-api-key", "google-search-api-key")
    "SERPER_API_KEY"              = @("seo-silo-serper-api-key", "SERPER_API_KEY")
    "SERPAPI_KEY"                 = @("seo-silo-serpapi-key", "SERPAPI_KEY")
    "BING_WEBMASTER_API_KEY"      = @("seo-silo-bing-webmaster-key", "BING_WEBMASTER_API_KEY")
    "OPEN_PAGERANK_API_KEY"       = @("seo-silo-open-pagerank-key", "OPEN_PAGERANK_API_KEY")
    "DATAFORSEO_LOGIN"            = @("seo-silo-dataforseo-login", "DATAFORSEO_LOGIN")
    "DATAFORSEO_PASSWORD"         = @("seo-silo-dataforseo-password", "DATAFORSEO_PASSWORD")
    "GOOGLE_ADS_DEVELOPER_TOKEN"  = @("seo-silo-google-ads-dev-token", "GOOGLE_ADS_DEVELOPER_TOKEN")
    "GOOGLE_ADS_CUSTOMER_ID"      = @("seo-silo-google-ads-customer-id", "GOOGLE_ADS_CUSTOMER_ID")
    "INDEXNOW_KEY"                = @("seo-silo-indexnow-key", "INDEXNOW_KEY")
    "TAVILY_API_KEY"              = @("TAVILY_API_KEY", "tavily-api-key")
    "LANGFUSE_HOST"               = @("LANGFUSE_HOST", "langfuse-host")
    "LANGFUSE_PUBLIC_KEY"         = @("LANGFUSE_PUBLIC_KEY", "langfuse-public-key")
    "LANGFUSE_SECRET_KEY"         = @("LANGFUSE_SECRET_KEY", "langfuse-secret-key")
    "GOOGLE_CLIENT_ID"            = @("GOOGLE_CLIENT_ID")
    "GOOGLE_CLIENT_SECRET"        = @("GOOGLE_CLIENT_SECRET")
    "SESSION_SECRET_KEY"          = @("OAUTH_STATE_SIGNING_KEY", "seo-silo-api-token")
    "SEARCH_SILO_DB"              = @("seo-silo-db-dsn")
    "SEARCH_SILO_API_TOKEN"       = @("seo-silo-api-token")
}
$secretBindings = [System.Collections.Generic.List[string]]::new()
foreach ($envName in $secretCandidates.Keys) {
    foreach ($secName in $secretCandidates[$envName]) {
        if ($existingSecrets -contains $secName) {
            $secretBindings.Add("${envName}=${secName}:latest")
            break
        }
    }
}
$secretBindings.Add("/config/sites.json=${sitesSecret}:latest")
$secrets = $secretBindings -join ","
Write-Host "Bound secrets : $secrets" -ForegroundColor DarkCyan

# 6. Create or update Cloud Run Job
$jobExists = gcloud run jobs describe search-silo-jobs --region=$Region --project=$Project --format="value(metadata.name)" 2>$null
$jobCmd = if ($jobExists) { "update" } else { "create" }
gcloud run jobs $jobCmd search-silo-jobs `
    --image=$Image `
    --region=$Region `
    --project=$Project `
    --set-cloudsql-instances=$SqlConnection `
    --set-env-vars="VERTEX_PROJECT=$Project,VERTEX_LOCATION=global,GEMINI_SEARCH_MODEL=gemini-3.1-pro-preview" `
    --set-secrets=$secrets `
    --task-timeout=900 `
    --max-retries=0 `
    --quiet

# 7. Create or update daily full-sweep Cloud Scheduler trigger (UTC)
$schedName = "search-silo-schedule"
$schedUri = "https://$Region-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/$Project/jobs/search-silo-jobs:run"
$sa = (gcloud projects describe $Project --format="value(projectNumber)" --quiet) + "-compute@developer.gserviceaccount.com"
$schedExists = gcloud scheduler jobs describe $schedName --location=$Region --project=$Project --format="value(name)" 2>$null
if ($schedExists) {
    gcloud scheduler jobs update http $schedName `
        --location=$Region --project=$Project `
        --schedule="$Schedule" --time-zone="Etc/UTC" `
        --uri=$schedUri --http-method=POST `
        --oauth-service-account-email=$sa --quiet
} else {
    gcloud scheduler jobs create http $schedName `
        --location=$Region --project=$Project `
        --schedule="$Schedule" --time-zone="Etc/UTC" `
        --uri=$schedUri --http-method=POST `
        --oauth-service-account-email=$sa --quiet
}

# 8. Optional: Deploy authenticated FastAPI service + WebUI Studio wired to Vertex AI + Langflow v1.14.1 + Langfuse
if ($DeployApi) {
    $envParts = [System.Collections.Generic.List[string]]::new()
    $envParts.Add("VERTEX_PROJECT=$Project")
    $envParts.Add("VERTEX_LOCATION=global")
    $envParts.Add("GEMINI_SEARCH_MODEL=gemini-3.1-pro-preview")
    $envParts.Add("LANGFLOW_URL=" + $(if ($env:LANGFLOW_URL) { $env:LANGFLOW_URL } else { "https://langflow-v2-30591337479.us-central1.run.app" }))
    $envParts.Add("PUBLIC_BASE_URL=" + $(if ($env:PUBLIC_BASE_URL) { $env:PUBLIC_BASE_URL } else { "https://search-silo-api-lbrrkcqwvq-nw.a.run.app" }))
    if ($AllowedGoogleEmails) { $envParts.Add("ALLOWED_GOOGLE_EMAILS=$AllowedGoogleEmails") }
    if ($DefaultLangflowFlowId) { $envParts.Add("DEFAULT_LANGFLOW_FLOW_ID=$DefaultLangflowFlowId") }
    if ($env:GCS_BRIEF_BUCKET) { $envParts.Add("GCS_BRIEF_BUCKET=$($env:GCS_BRIEF_BUCKET)") }
    $envVars = "^|^" + ($envParts -join "|")
    gcloud run deploy search-silo-api `
        --image=$Image `
        --region=$Region `
        --project=$Project `
        --allow-unauthenticated `
        --set-cloudsql-instances=$SqlConnection `
        --set-env-vars=$envVars `
        --set-secrets=$secrets `
        --command="uvicorn" `
        --args="search_silo.api:app,--host,0.0.0.0,--port,8080" `
        --quiet
}

Write-Host "Done. Run once manually with: gcloud run jobs execute search-silo-jobs --region=$Region --project=$Project --wait" -ForegroundColor Green
