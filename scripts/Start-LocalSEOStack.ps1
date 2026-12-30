<#
.SYNOPSIS
    Windows PowerShell launcher for the Unified Local SEO/GEO Stack (zero GCP / zero paid APIs).

.DESCRIPTION
    Thin wrapper around scripts/local_doctor.py (Doctor mode), scripts/run_local_test_suite.py
    (TestFast / TestFull modes), scripts/local_export_bundle.py (Bundle mode),
    scripts/local_site_audit_cli.py (SiteAudit mode), scripts/local_article_gate_cli.py
    (ArticleGate mode), and scripts/run_local_stack.py for all three local services:
      1. Root SEO/GEO Framework API     (default http://127.0.0.1:8080)
      2. Search Silo Studio & API       (default http://127.0.0.1:8081)
      3. Waterfall Content OS v2 Runner (default http://127.0.0.1:8082)

    Never calls GCP or paid third-party APIs and contains no hardcoded secrets.

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Doctor -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Check -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bridge -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Check -BridgeCheck -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Serve

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Status -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFast -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode TestFull -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -OutputDir .local_runtime/handoff -IncludeDoctor -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Bundle -VerifyBundle .local_runtime/handoff -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode SiteAudit -HtmlFile page.html -Url https://example.com/ -OutputDir .local_runtime/audit -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode ArticleGate -Article article.md -MinScore 70 -OutputJson .local_runtime/gate.json -Json
#>
[CmdletBinding()]
param(
    [ValidateSet('Doctor', 'Check', 'Bridge', 'Serve', 'Status', 'TestFast', 'TestFull', 'Bundle', 'SiteAudit', 'ArticleGate')]
    [string]$Mode = 'Check',

    [switch]$BridgeCheck,

    [switch]$Json,

    [switch]$DryRun,

    [string]$OutputDir = '',

    [string]$Brief = '',

    [string]$Article = '',

    [string]$Audit = '',

    [string]$VerifyBundle = '',

    [switch]$IncludeDoctor,

    [string[]]$HtmlFile = @(),

    [string]$Url = '',

    [string]$MinScore = '',

    [string]$OutputJson = '',

    [ValidateNotNullOrEmpty()]
    [string]$HostAddress = '127.0.0.1',

    [ValidateRange(1, 65535)]
    [int]$RootPort = 8080,

    [ValidateRange(1, 65535)]
    [int]$SearchSiloPort = 8081,

    [ValidateRange(1, 65535)]
    [int]$WaterfallPort = 8082,

    [string]$RuntimeDir = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
$launcherScript = Join-Path $scriptDir 'run_local_stack.py'
$doctorScript = Join-Path $scriptDir 'local_doctor.py'
$testSuiteScript = Join-Path $scriptDir 'run_local_test_suite.py'
$bundleScript = Join-Path $scriptDir 'local_export_bundle.py'
$siteAuditScript = Join-Path $scriptDir 'local_site_audit_cli.py'
$articleGateScript = Join-Path $scriptDir 'local_article_gate_cli.py'

if ($Mode -eq 'Doctor') {
    if (-not (Test-Path -LiteralPath $doctorScript -PathType Leaf)) {
        throw "Local doctor script not found: $doctorScript"
    }
} elseif ($Mode -eq 'TestFast' -or $Mode -eq 'TestFull') {
    if (-not (Test-Path -LiteralPath $testSuiteScript -PathType Leaf)) {
        throw "Local test suite script not found: $testSuiteScript"
    }
} elseif ($Mode -eq 'Bundle') {
    if (-not (Test-Path -LiteralPath $bundleScript -PathType Leaf)) {
        throw "Local export bundle script not found: $bundleScript"
    }
} elseif ($Mode -eq 'SiteAudit') {
    if (-not (Test-Path -LiteralPath $siteAuditScript -PathType Leaf)) {
        throw "Local site audit script not found: $siteAuditScript"
    }
} elseif ($Mode -eq 'ArticleGate') {
    if (-not (Test-Path -LiteralPath $articleGateScript -PathType Leaf)) {
        throw "Local article gate script not found: $articleGateScript"
    }
} else {
    if (-not (Test-Path -LiteralPath $launcherScript -PathType Leaf)) {
        throw "Local stack launcher script not found: $launcherScript"
    }
}

$pythonCmd = Get-Command -Name 'python' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
$pythonExe = $null
$pythonPrefixArgs = @()

if ($null -ne $pythonCmd) {
    $pythonExe = $pythonCmd.Source
} else {
    foreach ($venvRel in @('.venv\Scripts\python.exe', 'venv\Scripts\python.exe')) {
        $venvCandidate = Join-Path $repoRoot $venvRel
        if (Test-Path -LiteralPath $venvCandidate -PathType Leaf) {
            $pythonExe = $venvCandidate
            break
        }
    }
    if ([string]::IsNullOrWhiteSpace($pythonExe)) {
        $pyLauncher = Get-Command -Name 'py' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $pyLauncher) {
            $pythonExe = $pyLauncher.Source
            $pythonPrefixArgs = @('-3')
        }
    }
}

if ([string]::IsNullOrWhiteSpace($pythonExe)) {
    throw 'Python interpreter not found on PATH (or .venv\Scripts\python.exe / venv\Scripts\python.exe). Install Python 3.11+ and retry.'
}

$cliArgs = New-Object System.Collections.Generic.List[string]
foreach ($prefixArg in $pythonPrefixArgs) {
    [void]$cliArgs.Add($prefixArg)
}

if ($Mode -eq 'Doctor') {
    [void]$cliArgs.Add($doctorScript)
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
    [void]$cliArgs.Add('--host')
    [void]$cliArgs.Add($HostAddress.Trim())
    [void]$cliArgs.Add('--ports')
    [void]$cliArgs.Add("$RootPort,$SearchSiloPort,$WaterfallPort")
} elseif ($Mode -eq 'TestFast' -or $Mode -eq 'TestFull') {
    $suiteProfile = if ($Mode -eq 'TestFast') { 'fast' } else { 'full' }
    [void]$cliArgs.Add($testSuiteScript)
    [void]$cliArgs.Add('--profile')
    [void]$cliArgs.Add($suiteProfile)
    if ($DryRun.IsPresent) {
        [void]$cliArgs.Add('--dry-run')
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
} elseif ($Mode -eq 'Bundle') {
    [void]$cliArgs.Add($bundleScript)
    if (-not [string]::IsNullOrWhiteSpace($VerifyBundle)) {
        [void]$cliArgs.Add('--verify')
        [void]$cliArgs.Add($VerifyBundle)
    } else {
        if (-not [string]::IsNullOrWhiteSpace($OutputDir)) {
            [void]$cliArgs.Add('--output-dir')
            [void]$cliArgs.Add($OutputDir)
        }
        if (-not [string]::IsNullOrWhiteSpace($Brief)) {
            [void]$cliArgs.Add('--brief')
            [void]$cliArgs.Add($Brief)
        }
        if (-not [string]::IsNullOrWhiteSpace($Article)) {
            [void]$cliArgs.Add('--article')
            [void]$cliArgs.Add($Article)
        }
        if (-not [string]::IsNullOrWhiteSpace($Audit)) {
            [void]$cliArgs.Add('--audit')
            [void]$cliArgs.Add($Audit)
        }
        if ($IncludeDoctor.IsPresent) {
            [void]$cliArgs.Add('--include-doctor')
        }
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
} elseif ($Mode -eq 'SiteAudit') {
    [void]$cliArgs.Add($siteAuditScript)
    foreach ($hf in $HtmlFile) {
        if (-not [string]::IsNullOrWhiteSpace($hf)) {
            [void]$cliArgs.Add('--html-file')
            [void]$cliArgs.Add($hf)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($Url)) {
        [void]$cliArgs.Add('--url')
        [void]$cliArgs.Add($Url)
    }
    if (-not [string]::IsNullOrWhiteSpace($OutputDir)) {
        [void]$cliArgs.Add('--output-dir')
        [void]$cliArgs.Add($OutputDir)
    }
    if (-not [string]::IsNullOrWhiteSpace($MinScore)) {
        [void]$cliArgs.Add('--min-score')
        [void]$cliArgs.Add($MinScore.Trim())
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
} elseif ($Mode -eq 'ArticleGate') {
    [void]$cliArgs.Add($articleGateScript)
    if (-not [string]::IsNullOrWhiteSpace($Article)) {
        [void]$cliArgs.Add('--article')
        [void]$cliArgs.Add($Article)
    }
    if (-not [string]::IsNullOrWhiteSpace($MinScore)) {
        [void]$cliArgs.Add('--min-score')
        [void]$cliArgs.Add($MinScore.Trim())
    }
    if (-not [string]::IsNullOrWhiteSpace($OutputJson)) {
        [void]$cliArgs.Add('--output-json')
        [void]$cliArgs.Add($OutputJson)
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
} else {
    $modeFlag = switch ($Mode) {
        'Check'  { '--check' }
        'Bridge' { '--check' }
        'Serve'  { '--serve' }
        'Status' { '--status' }
    }

    [void]$cliArgs.Add($launcherScript)
    [void]$cliArgs.Add($modeFlag)

    if ($Mode -eq 'Bridge' -or $BridgeCheck.IsPresent) {
        [void]$cliArgs.Add('--bridge-check')
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }

    [void]$cliArgs.Add('--host')
    [void]$cliArgs.Add($HostAddress.Trim())
    [void]$cliArgs.Add('--root-port')
    [void]$cliArgs.Add($RootPort.ToString())
    [void]$cliArgs.Add('--search-silo-port')
    [void]$cliArgs.Add($SearchSiloPort.ToString())
    [void]$cliArgs.Add('--waterfall-port')
    [void]$cliArgs.Add($WaterfallPort.ToString())

    if (-not [string]::IsNullOrWhiteSpace($RuntimeDir)) {
        [void]$cliArgs.Add('--runtime-dir')
        [void]$cliArgs.Add($RuntimeDir)
    }
}

Push-Location -LiteralPath $repoRoot
try {
    & $pythonExe @($cliArgs.ToArray())
    $exitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
} finally {
    Pop-Location
}

exit $exitCode
