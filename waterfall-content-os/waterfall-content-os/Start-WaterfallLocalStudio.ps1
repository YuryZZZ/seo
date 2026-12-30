<#
.SYNOPSIS
    Turnkey Windows launcher for the Enterprise Waterfall v2 Local PC Studio (zero GCP spend).

.DESCRIPTION
    Starts `scripts/run_local_waterfall_server.py` on localhost, waits until `/health`
    responds HTTP 200, optionally runs `scripts/local_smoke_demo.py` to generate 2
    verified showcase articles, and optionally opens the Local Studio UI in your browser.

.EXAMPLE
    .\Start-WaterfallLocalStudio.ps1 -OpenBrowser

.EXAMPLE
    .\Start-WaterfallLocalStudio.ps1 -Port 8090 -OpenBrowser -GenerateDemo -RunBenchmark
#>
[CmdletBinding()]
param(
    [int]$Port = 8088,
    [string]$HostAddress = "127.0.0.1",
    [string]$StateDir = "",
    [switch]$OpenBrowser,
    [switch]$GenerateDemo,
    [string]$DemoOutputDir = "",
    [switch]$RunBenchmark,
    [string]$BenchmarkOutputDir = "",
    [int]$HealthTimeoutSeconds = 30,
    [switch]$Quiet,
    [switch]$Background
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = $PSScriptRoot
$ServerScript = Join-Path $RepoRoot "scripts\run_local_waterfall_server.py"
$DemoScript = Join-Path $RepoRoot "scripts\local_smoke_demo.py"
$BenchmarkScript = Join-Path $RepoRoot "scripts\local_quality_benchmark.py"

if (-not (Test-Path -LiteralPath $ServerScript)) {
    throw "Local server script not found: $ServerScript"
}

$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
    $PythonCmd = Get-Command py -ErrorAction SilentlyContinue
}
if (-not $PythonCmd) {
    throw "Python 3 was not found on PATH. Install Python 3.10+ and retry."
}

$ServerArgs = @($ServerScript, "--host", $HostAddress, "--port", "$Port")
if (-not [string]::IsNullOrWhiteSpace($StateDir)) {
    $ServerArgs += @("--state-dir", $StateDir)
}
if ($Quiet) {
    $ServerArgs += "--quiet"
}

$BaseUrl = "http://${HostAddress}:${Port}"
$HealthUrl = "${BaseUrl}/health"
$StudioUrl = "${BaseUrl}/v2/studio"

Write-Host "[Waterfall Local Studio] Starting local server on $BaseUrl ..." -ForegroundColor Cyan
$Proc = Start-Process -FilePath $PythonCmd.Source -ArgumentList $ServerArgs -WorkingDirectory $RepoRoot -PassThru -NoNewWindow

$Healthy = $false
$Deadline = (Get-Date).AddSeconds([Math]::Max(5, $HealthTimeoutSeconds))

try {
    while ((Get-Date) -lt $Deadline) {
        if ($Proc.HasExited) {
            throw "Local server exited prematurely with code $($Proc.ExitCode)."
        }
        try {
            $Resp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
            if ($Resp.StatusCode -eq 200) {
                $Healthy = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 350
        }
    }

    if (-not $Healthy) {
        throw "Timed out after ${HealthTimeoutSeconds}s waiting for $HealthUrl."
    }

    Write-Host "[Waterfall Local Studio] Healthy! (PID $($Proc.Id))" -ForegroundColor Green
    Write-Host "  Studio UI:        $StudioUrl"
    Write-Host "  Health:           $HealthUrl"
    Write-Host "  Local Config:     ${BaseUrl}/v2/local-config"
    Write-Host "  Local Providers:  ${BaseUrl}/v2/local-providers"
    Write-Host "  Local Graphs:     ${BaseUrl}/v2/local-graphs"
    Write-Host "  System Readiness: ${BaseUrl}/v2/system-readiness"
    Write-Host "  60-Col Audit:     ${BaseUrl}/v2/column-wiring-audit"

    if ($GenerateDemo) {
        if (-not (Test-Path -LiteralPath $DemoScript)) {
            throw "Smoke demo script not found: $DemoScript"
        }
        $DemoArgs = @($DemoScript)
        if (-not [string]::IsNullOrWhiteSpace($DemoOutputDir)) {
            $DemoArgs += @("--output-dir", $DemoOutputDir)
        }
        Write-Host "[Waterfall Local Studio] Running showcase smoke demo..." -ForegroundColor Cyan
        & $PythonCmd.Source @DemoArgs
        if ($LASTEXITCODE -ne 0) {
            throw "local_smoke_demo.py failed with exit code $LASTEXITCODE."
        }
    }

    if ($RunBenchmark) {
        if (-not (Test-Path -LiteralPath $BenchmarkScript)) {
            throw "Quality benchmark script not found: $BenchmarkScript"
        }
        $BenchArgs = @($BenchmarkScript, "--dry-run")
        if (-not [string]::IsNullOrWhiteSpace($BenchmarkOutputDir)) {
            $BenchArgs += @("--output-dir", $BenchmarkOutputDir)
        }
        Write-Host "[Waterfall Local Studio] Running 4-archetype quality benchmark..." -ForegroundColor Cyan
        & $PythonCmd.Source @BenchArgs
        if ($LASTEXITCODE -ne 0) {
            throw "local_quality_benchmark.py failed with exit code $LASTEXITCODE."
        }
    }

    if ($OpenBrowser) {
        Write-Host "[Waterfall Local Studio] Opening $StudioUrl in default browser..." -ForegroundColor Cyan
        Start-Process $StudioUrl
    }

    if ($Background) {
        Write-Host "[Waterfall Local Studio] Running in background (PID $($Proc.Id)). Stop with: Stop-Process -Id $($Proc.Id)" -ForegroundColor Yellow
        return
    }

    Write-Host "[Waterfall Local Studio] Press Ctrl+C to stop the local server." -ForegroundColor DarkGray
    Wait-Process -Id $Proc.Id
}
finally {
    if ((-not $Background) -and $Proc -and (-not $Proc.HasExited)) {
        Write-Host "`n[Waterfall Local Studio] Stopping server (PID $($Proc.Id))..." -ForegroundColor Yellow
        Stop-Process -Id $Proc.Id -Force -ErrorAction SilentlyContinue
    }
}
