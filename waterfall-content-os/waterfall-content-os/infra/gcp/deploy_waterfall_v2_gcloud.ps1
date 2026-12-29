param(
    [Parameter(Mandatory=$true)][string]$ProjectId,
    [string]$Region = "europe-west2",
    [string]$ServiceName = "seo-waterfall-v2-runner",
    [string]$VertexProject = "",
    [string]$Tag = "v4-8-12",
    [switch]$Execute
)

# Safety guard: refuse to overwrite any frozen V19.6 / cross-project baseline services.
$FrozenServices = @(
    "legalai-sft-direct", "lakf-bridge", "api-gateway", "docworks-ai",
    "docworks-api-gateway", "docworks-editor-backend", "docworks-orchestrator",
    "lakf-mcp", "lakf-forensics", "lakf-intelligence", "langfuse-server"
)
if ($FrozenServices -contains $ServiceName) {
    throw "BLOCKED: '$ServiceName' is a frozen baseline service. Choose a new isolated service name."
}

$BucketName = "$ProjectId-seo-waterfall-v2-assets"
$Commands = @(
    "gcloud storage buckets create gs://$BucketName --project=$ProjectId --location=$Region --uniform-bucket-level-access",
    "gcloud artifacts repositories create seo-waterfall --repository-format=docker --location=$Region --project=$ProjectId",
    "gcloud builds submit --project=$ProjectId --config=waterfall-content-os/waterfall-content-os/infra/gcp/cloudbuild.waterfall-v2.yaml --ignore-file=waterfall-content-os/waterfall-content-os/infra/gcp/.gcloudignore.waterfall-v2 `"--substitutions=_REGION=$Region,_SERVICE_NAME=$ServiceName,_TAG=$Tag`""
)

if (-not $Execute) {
    Write-Host "[DRY RUN] No GCP resources created or modified. Review commands:" -ForegroundColor Yellow
    $Commands | ForEach-Object { Write-Host "  $_" }
    Write-Host "`nPass -Execute after confirming project, region, secrets, and billing impact." -ForegroundColor Cyan
    exit 0
}

foreach ($Cmd in $Commands) {
    Write-Host "Running: $Cmd" -ForegroundColor Green
    Invoke-Expression $Cmd
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
