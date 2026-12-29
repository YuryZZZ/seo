$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$planningDir = Join-Path (Split-Path -Parent $root) "planning"
$logsDir = Join-Path $planningDir "smoke_logs"
$sampleJob = Join-Path $root "examples\sample_job.json"
$resultPath = Join-Path $planningDir "WATERFALL_OS_SMOKE_RESULT.json"
$postgresName = "waterfall-smoke-postgres"
$databaseUrl = "postgresql://postgres:localdev@localhost:55432/waterfall_os"
$apiPort = "4400"

New-Item -ItemType Directory -Force -Path $planningDir | Out-Null
New-Item -ItemType Directory -Force -Path $logsDir | Out-Null
Get-ChildItem -Path $logsDir -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue

function Start-ServiceProcess([string]$command, [string]$stdoutPath, [string]$stderrPath) {
  return Start-Process powershell -ArgumentList "-NoProfile", "-Command", $command -RedirectStandardOutput $stdoutPath -RedirectStandardError $stderrPath -PassThru
}

function Stop-PortListeners([int[]]$ports) {
  foreach ($port in $ports) {
    $listeners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($listener in $listeners) {
      if ($listener.OwningProcess) {
        try { Stop-Process -Id $listener.OwningProcess -Force -ErrorAction Stop } catch {}
      }
    }
  }
}

function Wait-ForApi([string]$url) {
  for ($i = 0; $i -lt 90; $i++) {
    try {
      $health = Invoke-RestMethod -Uri $url -Method Get
      if ($health.status -eq "ok") { return $health }
    } catch {}
    Start-Sleep -Seconds 2
  }
  throw "API did not become healthy in time."
}

function Wait-ForJob([string]$jobId) {
  for ($i = 0; $i -lt 180; $i++) {
    $details = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/jobs/" + $jobId) -Method Get
    if ($details.job.status -in @("completed", "failed")) { return $details }
    Start-Sleep -Seconds 2
  }
  throw "Job $jobId did not finish in time."
}

function Wait-ForExperiment([string]$experimentId) {
  for ($i = 0; $i -lt 120; $i++) {
    $details = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/experiments/" + $experimentId) -Method Get
    if ($details.experiment.status -in @("completed", "failed")) { return $details }
    Start-Sleep -Seconds 2
  }
  throw "Experiment $experimentId did not finish in time."
}

$apiProc = $null
$engineProc = $null
$runnerProc = $null

try {
  Stop-PortListeners @(4400)
  try { docker rm -f $postgresName 2>$null | Out-Null } catch {}
  docker run -d --name $postgresName -e POSTGRES_DB=waterfall_os -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=localdev -p 55432:5432 postgres:16-alpine | Out-Null
  Start-Sleep -Seconds 8

  $env:DATABASE_URL = $databaseUrl
  $env:WATERFALL_STUB_MODE = "1"
  $env:API_PORT = $apiPort

  pnpm db:init
  pnpm db:seed
  pnpm db:import-full-field-library

  $apiProc = Start-ServiceProcess "Set-Location '$root'; `$env:DATABASE_URL='$databaseUrl'; `$env:API_PORT='$apiPort'; pnpm exec tsx apps/api/src/index.ts" (Join-Path $logsDir "api.out.log") (Join-Path $logsDir "api.err.log")
  $engineProc = Start-ServiceProcess "Set-Location '$root'; `$env:DATABASE_URL='$databaseUrl'; `$env:WATERFALL_STUB_MODE='1'; pnpm exec tsx apps/engine/src/index.ts" (Join-Path $logsDir "engine.out.log") (Join-Path $logsDir "engine.err.log")
  $runnerProc = Start-ServiceProcess "Set-Location '$root'; `$env:DATABASE_URL='$databaseUrl'; pnpm exec tsx apps/experiment-runner/src/index.ts" (Join-Path $logsDir "runner.out.log") (Join-Path $logsDir "runner.err.log")

  $health = Wait-ForApi ("http://localhost:" + $apiPort + "/health")
  $integrity = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/fields/library-integrity") -Method Get
  $localTemplate = $integrity.templates | Where-Object { $_.template_key -eq "local_service" } | Select-Object -First 1
  if ($null -eq $localTemplate -or -not $localTemplate.ok) {
    throw "Field library integrity failed for local_service template."
  }
  $compile = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/fields/compile") -Method Post -ContentType "application/json" -Body (@{ created_by = "smoke-script"; template_key = "local_service" } | ConvertTo-Json)

  $job = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/jobs") -Method Post -ContentType "application/json" -Body (Get-Content $sampleJob -Raw)
  $jobDetails = Wait-ForJob $job.job_id
  if ($jobDetails.job.status -ne "completed") {
    throw "Smoke job failed with status $($jobDetails.job.status)"
  }

  $experiment = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/experiments") -Method Post -ContentType "application/json" -Body (@{ experiment_name = "Smoke Experiment"; base_field_id = "L2-101" } | ConvertTo-Json)
  $variant = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/experiments/" + $experiment.experiment_id + "/variants") -Method Post -ContentType "application/json" -Body (@{ variant_name = "smoke-variant"; si_objective = "Smoke variant"; dp_template = "Return JSON with intent and why."; model_id = "gpt-4o"; temperature = 0.1 } | ConvertTo-Json)
  $launch = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/experiments/" + $experiment.experiment_id + "/launch") -Method Post -ContentType "application/json" -Body (@{ dataset = @(@{ keyword = "boiler repair"; location = "Kensington, London" }) } | ConvertTo-Json -Depth 5)
  $experimentDetails = Wait-ForExperiment $experiment.experiment_id
  if ($experimentDetails.experiment.status -ne "completed") {
    throw "Smoke experiment failed with status $($experimentDetails.experiment.status)"
  }
  $artifacts = Invoke-RestMethod -Uri ("http://localhost:" + $apiPort + "/api/fields/compiled-artifacts") -Method Get

  $summary = @{
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    health = $health
    integrity = @{
      overall_ok = $integrity.ok
      local_service_ok = $localTemplate.ok
      global_missing_dependency_count = $integrity.summary.global_missing_dependency_count
    }
    compile = @{
      artifact_hash = $compile.artifact_hash
      field_count = ($compile.fields | Measure-Object).Count
      order_count = ($compile.order | Measure-Object).Count
    }
    job = @{
      job_id = $job.job_id
      status = $jobDetails.job.status
      field_value_count = ($jobDetails.field_values | Measure-Object).Count
      runtime_context_count = ($jobDetails.runtime_context | Measure-Object).Count
    }
    experiment = @{
      experiment_id = $experiment.experiment_id
      variant_id = $variant.variant_id
      queued_runs = $launch.queued_runs
      run_count = ($experimentDetails.runs | Measure-Object).Count
      status = $experimentDetails.experiment.status
    }
    compiled_artifact_count = ($artifacts | Measure-Object).Count
    logs_dir = $logsDir
  }

  $summary | ConvertTo-Json -Depth 8 | Set-Content $resultPath
  Get-Content $resultPath
}
finally {
  foreach ($proc in @($apiProc, $engineProc, $runnerProc)) {
    if ($null -ne $proc -and -not $proc.HasExited) {
      Stop-Process -Id $proc.Id -Force
    }
  }
  try { docker rm -f $postgresName 2>$null | Out-Null } catch {}
}
