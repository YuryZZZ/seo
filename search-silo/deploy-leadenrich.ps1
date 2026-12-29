<#
.SYNOPSIS
    Build and deploy search-silo (Cloud Run Job + API Service + Cloud Scheduler) to an isolated GCP project via env vars.
.DESCRIPTION
    100% env-parameterized deployment script (GCP_PROJECT, GCP_REGION, CLOUD_SQL_INSTANCE, GCS_BRIEF_BUCKET),
    mounts Secret Manager keys (including dedicated VAULT_ENCRYPTION_KEY `seo-silo-vault-key` and separate
    SESSION_SECRET_KEY, never reusing seo-silo-api-token), connects to Cloud SQL Postgres, schedules the
    daily UTC full sweep ($Schedule, default: "0 6 * * *"), and wires a separate lightweight queue-poll
    Cloud Scheduler job ($QueuePollSchedule, default: "*/15 * * * *", invoking `--poll-queue` with 0 external
    API calls when idle).
    Cross-project guard: leadenrich-a2b9d URL/flow defaults apply ONLY when -Project is "leadenrich-a2b9d";
    other projects must supply explicit non-leadenrich URLs and fail fast if omitted or pointing to leadenrich-a2b9d.
.EXAMPLE
    $env:GCP_PROJECT="my-seo-project"; $env:CLOUD_SQL_INSTANCE="my-pg"; .\deploy-leadenrich.ps1 -SitesConfig .\sites.json -DeployApi
#>
[CmdletBinding()]
param(
    [string]$Project = $(if ($env:GCP_PROJECT) { $env:GCP_PROJECT } else { "" }),
    [string]$Region = $(if ($env:GCP_REGION) { $env:GCP_REGION } else { "europe-west2" }),
    [string]$SqlInstance = $(if ($env:CLOUD_SQL_INSTANCE) { $env:CLOUD_SQL_INSTANCE } else { "" }),
    [string]$DbName = $(if ($env:SEARCH_SILO_DB_NAME) { $env:SEARCH_SILO_DB_NAME } else { "search_silo" }),
    [string]$SitesConfig = ".\sites.json",
    [string]$Schedule = "0 6 * * *",
    [string]$QueuePollSchedule = "*/15 * * * *",
    [string]$VertexProject = $(if ($env:VERTEX_PROJECT) { $env:VERTEX_PROJECT } else { "" }),
    [string]$GeminiSearchModel = "gemini-4-carbon",
    [string]$GcsBriefBucket = $(if ($env:GCS_BRIEF_BUCKET) { $env:GCS_BRIEF_BUCKET } else { "" }),
    [string]$LangflowUrl = $(if ($env:LANGFLOW_URL) { $env:LANGFLOW_URL } else { "" }),
    [string]$FastapiLlmUrl = $(if ($env:STATELESS_LLM_PROXY_URL) { $env:STATELESS_LLM_PROXY_URL } else { "" }),
    [string]$PublicBaseUrl = $(if ($env:PUBLIC_BASE_URL) { $env:PUBLIC_BASE_URL } else { "" }),
    [string]$DefaultLangflowFlowId = $(if ($env:DEFAULT_LANGFLOW_FLOW_ID) { $env:DEFAULT_LANGFLOW_FLOW_ID } else { "" }),
    [string]$VaultEncryptionKeySecret = $(if ($env:VAULT_ENCRYPTION_KEY_SECRET) { $env:VAULT_ENCRYPTION_KEY_SECRET } else { "" }),
    [string]$VaultLegacyKeysSecret = $(if ($env:VAULT_LEGACY_KEYS_SECRET) { $env:VAULT_LEGACY_KEYS_SECRET } else { "" }),
    [string]$AllowedGoogleEmails = $(if ($env:ALLOWED_GOOGLE_EMAILS) { $env:ALLOWED_GOOGLE_EMAILS } else { "" }),
    [string]$OAuthBrokerBaseUrl = $(if ($env:OAUTH_BROKER_BASE_URL) { $env:OAUTH_BROKER_BASE_URL } else { "" }),
    [switch]$DeployApi,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$leadenrichProject = "leadenrich-a2b9d"
$leadenrichLangflowUrl = "https://langflow-v2-30591337479.us-central1.run.app"
$leadenrichFastapiLlmUrl = "https://stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app/v1"
$leadenrichPublicBaseUrl = "https://search-silo-api-lbrrkcqwvq-nw.a.run.app"
$leadenrichFlowId = "e79c95f7-5dba-4b08-b9c6-514447949982"

if (-not $Project) {
    throw "Set `$env:GCP_PROJECT or pass -Project explicitly (no hardcoded project ID)."
}
if ($Project -eq $leadenrichProject) {
    if (-not $VertexProject) {
        $VertexProject = $Project
    }
    if (-not $LangflowUrl) { $LangflowUrl = $leadenrichLangflowUrl }
    if (-not $FastapiLlmUrl) { $FastapiLlmUrl = $leadenrichFastapiLlmUrl }
    if (-not $PublicBaseUrl) { $PublicBaseUrl = $leadenrichPublicBaseUrl }
    if (-not $DefaultLangflowFlowId) { $DefaultLangflowFlowId = $leadenrichFlowId }
    if (-not $OAuthBrokerBaseUrl) { $OAuthBrokerBaseUrl = "https://project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app" }
} else {
    if (-not $VertexProject) {
        $VertexProject = $Project
    }
    $leadenrichMarkers = @(
        $leadenrichProject,
        "langflow-v2-30591337479.us-central1.run.app",
        "stateless-llm-proxy-nrlzg5ezsa-uc.a.run.app",
        "search-silo-api-lbrrkcqwvq-nw.a.run.app",
        "project-collector-oauth-broker-lbrrkcqwvq-uc.a.run.app"
    )
    foreach ($entry in @(
        @{ Name = "LangflowUrl"; Value = $LangflowUrl },
        @{ Name = "FastapiLlmUrl"; Value = $FastapiLlmUrl },
        @{ Name = "PublicBaseUrl"; Value = $PublicBaseUrl },
        @{ Name = "OAuthBrokerBaseUrl"; Value = $OAuthBrokerBaseUrl }
    )) {
        if ($entry.Value) {
            foreach ($marker in $leadenrichMarkers) {
                if ($entry.Value -like "*$marker*") {
                    throw "Cross-project guard: -$($entry.Name) ('$($entry.Value)') points to $leadenrichProject while deploying to '$Project'. Supply a target URL for '$Project'."
                }
            }
        }
    }
    if ($DefaultLangflowFlowId -eq $leadenrichFlowId) {
        throw "Cross-project guard: -DefaultLangflowFlowId ('$DefaultLangflowFlowId') belongs to $leadenrichProject while deploying to '$Project'. Supply a flow ID for '$Project'."
    }
    $missingExplicit = [System.Collections.Generic.List[string]]::new()
    if (-not $LangflowUrl) { $missingExplicit.Add("-LangflowUrl / LANGFLOW_URL") }
    if (-not $FastapiLlmUrl) { $missingExplicit.Add("-FastapiLlmUrl / STATELESS_LLM_PROXY_URL") }
    if (-not $PublicBaseUrl) { $missingExplicit.Add("-PublicBaseUrl / PUBLIC_BASE_URL") }
    if (-not $DefaultLangflowFlowId) { $missingExplicit.Add("-DefaultLangflowFlowId / DEFAULT_LANGFLOW_FLOW_ID") }
    if ($missingExplicit.Count -gt 0) {
        throw ("Deploying to non-leadenrich project '$Project' requires explicit parameters (no fallback to leadenrich-a2b9d URLs): " + ($missingExplicit -join ", "))
    }
}
if (-not $GcsBriefBucket) {
    $GcsBriefBucket = "$Project-search-silo-briefs"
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
Write-Host "Vertex Project: $VertexProject"
Write-Host "Region        : $Region"
Write-Host "Image         : $Image"
Write-Host "Cloud SQL     : $SqlConnection (db: $DbName)"
Write-Host "Sites config  : $SitesConfig"
Write-Host "Schedule      : $Schedule"
Write-Host "Queue Poll    : $QueuePollSchedule"
Write-Host "Public Base   : $PublicBaseUrl"
if ($VaultEncryptionKeySecret) {
    Write-Host "Vault Secret  : $VaultEncryptionKeySecret"
}
if ($VaultLegacyKeysSecret) {
    Write-Host "Vault Legacy  : $VaultLegacyKeysSecret"
}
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

# 5. Secret bindings (auto-detect every SEO + Langfuse secret present in the target project)
$existingSecrets = @(gcloud secrets list --project=$Project --format="value(name.basename())" --quiet)
if ($LASTEXITCODE -ne 0) {
    throw "Failed to list Secret Manager secrets in project '$Project' (exit code $LASTEXITCODE)."
}

# Fail-closed vault encryption key resolution/provisioning (S6 strict mode requires VAULT_ENCRYPTION_KEY)
$vaultKeySecret = if ($VaultEncryptionKeySecret) { $VaultEncryptionKeySecret } else { "seo-silo-vault-key" }
$vaultKeySecretName = ($vaultKeySecret -split ":", 2)[0]
if ($vaultKeySecretName -eq "seo-silo-api-token") {
    throw "VAULT_ENCRYPTION_KEY must use a dedicated secret, never 'seo-silo-api-token'."
}
if ($VaultEncryptionKeySecret) {
    if ($existingSecrets -notcontains $vaultKeySecretName) {
        throw "Vault encryption key secret '$vaultKeySecretName' not found in project '$Project'."
    }
} elseif (($existingSecrets -notcontains "seo-silo-vault-key") -and ($existingSecrets -notcontains "VAULT_ENCRYPTION_KEY")) {
    $rngBytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($rngBytes)
        $generatedVaultKey = [Convert]::ToBase64String($rngBytes)
        gcloud secrets create $vaultKeySecret --replication-policy=automatic --project=$Project --quiet
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create required VAULT_ENCRYPTION_KEY secret '$vaultKeySecret' in project '$Project' (exit code $LASTEXITCODE)."
        }
        $generatedVaultKey | gcloud secrets versions add $vaultKeySecret --data-file=- --project=$Project --quiet
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to add initial version to required VAULT_ENCRYPTION_KEY secret '$vaultKeySecret' in project '$Project' (exit code $LASTEXITCODE)."
        }
        $existingSecrets += $vaultKeySecret
    } catch {
        throw "Failed to provision required VAULT_ENCRYPTION_KEY secret '$vaultKeySecret' in project '$Project': $($_.Exception.Message)"
    } finally {
        $generatedVaultKey = $null
        $rng.Dispose()
        [Array]::Clear($rngBytes, 0, $rngBytes.Length)
    }
}

$resolvedVaultSecretName = if ($VaultEncryptionKeySecret) {
    $vaultKeySecretName
} elseif ($existingSecrets -contains "seo-silo-vault-key") {
    "seo-silo-vault-key"
} elseif ($existingSecrets -contains "VAULT_ENCRYPTION_KEY") {
    "VAULT_ENCRYPTION_KEY"
} else {
    throw "Required VAULT_ENCRYPTION_KEY secret was not found or provisioned in project '$Project'."
}
$enabledVaultVersions = @(gcloud secrets versions list $resolvedVaultSecretName --project=$Project --filter="state=ENABLED" --limit=1 --format="value(name)" --quiet)
if ($LASTEXITCODE -ne 0 -or -not ($enabledVaultVersions | Where-Object { $_ -and $_.Trim() })) {
    throw "Vault encryption key secret '$resolvedVaultSecretName' in project '$Project' has no ENABLED version."
}

if ($VaultLegacyKeysSecret) {
    $vaultLegacySecretName = ($VaultLegacyKeysSecret -split ":", 2)[0]
    if ($vaultLegacySecretName -eq "seo-silo-api-token") {
        throw "VAULT_LEGACY_KEYS must not use 'seo-silo-api-token'."
    }
    if ($existingSecrets -notcontains $vaultLegacySecretName) {
        throw "Vault legacy keys secret '$vaultLegacySecretName' not found in project '$Project'."
    }
    $enabledLegacyVersions = @(gcloud secrets versions list $vaultLegacySecretName --project=$Project --filter="state=ENABLED" --limit=1 --format="value(name)" --quiet)
    if ($LASTEXITCODE -ne 0 -or -not ($enabledLegacyVersions | Where-Object { $_ -and $_.Trim() })) {
        throw "Vault legacy keys secret '$vaultLegacySecretName' in project '$Project' has no ENABLED version."
    }
}

# Auto-provision a dedicated session signing secret (separate from seo-silo-api-token) if absent
$sessionKeySecret = "seo-silo-session-secret"
if (($existingSecrets -notcontains "OAUTH_STATE_SIGNING_KEY") -and ($existingSecrets -notcontains $sessionKeySecret)) {
    $sessBytes = New-Object byte[] 32
    $sessRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $sessRng.GetBytes($sessBytes)
        $generatedSessionKey = [Convert]::ToBase64String($sessBytes)
        gcloud secrets create $sessionKeySecret --replication-policy=automatic --project=$Project --quiet
        $generatedSessionKey | gcloud secrets versions add $sessionKeySecret --data-file=- --project=$Project --quiet
        $existingSecrets += $sessionKeySecret
    } finally {
        $generatedSessionKey = $null
        $sessRng.Dispose()
        [Array]::Clear($sessBytes, 0, $sessBytes.Length)
    }
}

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
    "STATELESS_LLM_PROXY_API_KEY" = @("STATELESS_LLM_PROXY_API_KEY")
    "LANGFUSE_HOST"               = @("LANGFUSE_HOST", "langfuse-host")
    "LANGFUSE_PUBLIC_KEY"         = @("LANGFUSE_PUBLIC_KEY", "langfuse-public-key")
    "LANGFUSE_SECRET_KEY"         = @("LANGFUSE_SECRET_KEY", "langfuse-secret-key")
    "GOOGLE_CLIENT_ID"            = @("GOOGLE_CLIENT_ID")
    "GOOGLE_CLIENT_SECRET"        = @("GOOGLE_CLIENT_SECRET")
    "MS_CLIENT_ID"                = @("MS_CLIENT_ID")
    "MS_CLIENT_SECRET"            = @("MS_CLIENT_SECRET")
    "SESSION_SECRET_KEY"          = @("OAUTH_STATE_SIGNING_KEY", "seo-silo-session-secret")
    "SEARCH_SILO_DB"              = @("seo-silo-db-dsn")
    "SEARCH_SILO_API_TOKEN"       = @("seo-silo-api-token")
    "LANGFUSE_HOST"               = @("SEO_LANGFUSE_HOST", "LANGFUSE_HOST")
    "LANGFUSE_PUBLIC_KEY"         = @("SEO_LANGFUSE_PUBLIC_KEY", "LANGFUSE_PUBLIC_KEY")
    "LANGFUSE_SECRET_KEY"         = @("SEO_LANGFUSE_SECRET_KEY", "LANGFUSE_SECRET_KEY")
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
if ($VaultEncryptionKeySecret) {
    $vaultRef = if ($VaultEncryptionKeySecret -match ":") { $VaultEncryptionKeySecret } else { "${VaultEncryptionKeySecret}:latest" }
    $secretBindings.Add("VAULT_ENCRYPTION_KEY=$vaultRef")
} else {
    foreach ($secName in @("seo-silo-vault-key", "VAULT_ENCRYPTION_KEY")) {
        if ($existingSecrets -contains $secName) {
            $secretBindings.Add("VAULT_ENCRYPTION_KEY=${secName}:latest")
            break
        }
    }
}
if (-not ($secretBindings | Where-Object { $_ -like "VAULT_ENCRYPTION_KEY=*" })) {
    throw "Fail-closed guard: VAULT_ENCRYPTION_KEY binding is missing; refusing to deploy S6 strict mode without VAULT_ENCRYPTION_KEY."
}
if ($VaultLegacyKeysSecret) {
    $vaultLegacyRef = if ($VaultLegacyKeysSecret -match ":") { $VaultLegacyKeysSecret } else { "${VaultLegacyKeysSecret}:latest" }
    $secretBindings.Add("VAULT_LEGACY_KEYS=$vaultLegacyRef")
} else {
    foreach ($legacySecName in @("seo-silo-vault-legacy-keys", "VAULT_LEGACY_KEYS")) {
        if ($existingSecrets -contains $legacySecName) {
            $secretBindings.Add("VAULT_LEGACY_KEYS=${legacySecName}:latest")
            break
        }
    }
}
$secretBindings.Add("/config/sites.json=${sitesSecret}:latest")
$secrets = $secretBindings -join ","
Write-Host "Bound secrets : $secrets" -ForegroundColor DarkCyan

$trustedHosts = [System.Collections.Generic.List[string]]::new()
foreach ($u in @($FastapiLlmUrl, $LangflowUrl)) {
    if ($u) {
        try {
            $h = ([System.Uri]$u).Host
            if ($h -and -not ($trustedHosts -contains $h)) { $trustedHosts.Add($h) }
        } catch {}
    }
}
if (-not ($trustedHosts -contains "cloud.langfuse.com")) { $trustedHosts.Add("cloud.langfuse.com") }
$trustedProxyHosts = $trustedHosts -join ","

# 6. Create or update Cloud Run Job
$jobExists = gcloud run jobs describe search-silo-jobs --region=$Region --project=$Project --format="value(metadata.name)" 2>$null
$jobCmd = if ($jobExists) { "update" } else { "create" }
$jobEnvParts = [System.Collections.Generic.List[string]]::new()
$jobEnvParts.Add("GCP_PROJECT=$Project")
$jobEnvParts.Add("VERTEX_PROJECT=$VertexProject")
$jobEnvParts.Add("VERTEX_LOCATION=global")
$jobEnvParts.Add("GEMINI_SEARCH_MODEL=$GeminiSearchModel")
$jobEnvParts.Add("STATELESS_LLM_PROXY_URL=$FastapiLlmUrl")
$jobEnvParts.Add("GCS_BRIEF_BUCKET=$GcsBriefBucket")
$jobEnvParts.Add("TRUSTED_PROXY_HOSTS=$trustedProxyHosts")
$jobEnvParts.Add("SEARCH_SILO_ENV=production")
if ($DefaultLangflowFlowId) { $jobEnvParts.Add("DEFAULT_LANGFLOW_FLOW_ID=$DefaultLangflowFlowId") }
if ($OAuthBrokerBaseUrl) { $jobEnvParts.Add("OAUTH_BROKER_BASE_URL=$OAuthBrokerBaseUrl") }
$jobEnvVars = "^|^" + ($jobEnvParts -join "|")
gcloud run jobs $jobCmd search-silo-jobs `
    --image=$Image `
    --region=$Region `
    --project=$Project `
    --set-cloudsql-instances=$SqlConnection `
    --set-env-vars=$jobEnvVars `
    --set-secrets=$secrets `
    --task-timeout=900 `
    --max-retries=0 `
    --quiet

# 7. Create or update Cloud Scheduler triggers (UTC):
#    - Daily full sweep ($Schedule, default: 0 6 * * *)
#    - Lightweight free queue poll ($QueuePollSchedule, default: */15 * * * *, --poll-queue only)
$schedUri = "https://$Region-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/$Project/jobs/search-silo-jobs:run"
$sa = (gcloud projects describe $Project --format="value(projectNumber)" --quiet) + "-compute@developer.gserviceaccount.com"

function Sync-SchedulerHttpJob {
    param(
        [string]$JobName,
        [string]$CronSchedule,
        [string]$MessageBody = ""
    )
    $exists = gcloud scheduler jobs describe $JobName --location=$Region --project=$Project --format="value(name)" 2>$null
    $action = if ($exists) { "update" } else { "create" }
    $cmdArgs = @(
        "scheduler", "jobs", $action, "http", $JobName,
        "--location=$Region",
        "--project=$Project",
        "--schedule=$CronSchedule",
        "--time-zone=Etc/UTC",
        "--uri=$schedUri",
        "--http-method=POST",
        "--oauth-service-account-email=$sa"
    )
    if ($MessageBody) {
        $cmdArgs += "--headers=Content-Type=application/json"
        $cmdArgs += "--message-body=$MessageBody"
    }
    $cmdArgs += "--quiet"
    & gcloud @cmdArgs
}

Sync-SchedulerHttpJob -JobName "search-silo-schedule" -CronSchedule $Schedule

if ($QueuePollSchedule) {
    $pollBody = (@{
        overrides = @{
            containerOverrides = @(
                @{
                    args = @("python", "-m", "search_silo.jobs", "--config", "/config/sites.json", "--poll-queue")
                }
            )
        }
    } | ConvertTo-Json -Depth 5 -Compress)
    Sync-SchedulerHttpJob -JobName "search-silo-queue-poll" -CronSchedule $QueuePollSchedule -MessageBody $pollBody
}

# 8. Optional: Deploy authenticated FastAPI service + WebUI Studio wired to Vertex AI + Langflow v1.14.1 + Langfuse
if ($DeployApi) {
    $envParts = [System.Collections.Generic.List[string]]::new()
    $envParts.Add("GCP_PROJECT=$Project")
    $envParts.Add("VERTEX_PROJECT=$VertexProject")
    $envParts.Add("VERTEX_LOCATION=global")
    $envParts.Add("GEMINI_SEARCH_MODEL=$GeminiSearchModel")
    $envParts.Add("STATELESS_LLM_PROXY_URL=$FastapiLlmUrl")
    $envParts.Add("GCS_BRIEF_BUCKET=$GcsBriefBucket")
    $envParts.Add("TRUSTED_PROXY_HOSTS=$trustedProxyHosts")
    $envParts.Add("SEARCH_SILO_ENV=production")
    if ($LangflowUrl) { $envParts.Add("LANGFLOW_URL=$LangflowUrl") }
    if ($PublicBaseUrl) { $envParts.Add("PUBLIC_BASE_URL=$PublicBaseUrl") }
    if ($AllowedGoogleEmails) { $envParts.Add("ALLOWED_GOOGLE_EMAILS=$AllowedGoogleEmails") }
    if ($DefaultLangflowFlowId) { $envParts.Add("DEFAULT_LANGFLOW_FLOW_ID=$DefaultLangflowFlowId") }
    if ($OAuthBrokerBaseUrl) { $envParts.Add("OAUTH_BROKER_BASE_URL=$OAuthBrokerBaseUrl") }
    $envVars = "^|^" + ($envParts -join "|")
    gcloud run deploy search-silo-api `
        --image=$Image `
        --region=$Region `
        --project=$Project `
        --allow-unauthenticated `
        --timeout=300 `
        --set-cloudsql-instances=$SqlConnection `
        --set-env-vars=$envVars `
        --set-secrets=$secrets `
        --command="uvicorn" `
        --args="search_silo.api:app,--host,0.0.0.0,--port,8080" `
        --quiet
}

Write-Host "Done. Run once manually with: gcloud run jobs execute search-silo-jobs --region=$Region --project=$Project --wait" -ForegroundColor Green
