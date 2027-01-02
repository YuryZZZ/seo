<#
.SYNOPSIS
    Windows PowerShell launcher for the Unified Local SEO/GEO Stack (zero GCP / zero paid APIs).

.DESCRIPTION
    Thin wrapper around scripts/local_doctor.py (Doctor mode), scripts/run_local_test_suite.py
    (TestFast / TestFull modes), scripts/local_export_bundle.py (Bundle mode),
    scripts/local_site_audit_cli.py (SiteAudit mode), scripts/local_article_gate_cli.py
    (ArticleGate mode), scripts/local_evidence_interview_cli.py (Interview mode),
    scripts/local_run_offline_pipeline.py (Pipeline mode),
    waterfall-content-os/waterfall-content-os/scripts/search_silo_pages.py (Handoff mode),
    and scripts/run_local_stack.py
    for all three local services:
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

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Interview -SiteUrl https://example.com -Keyword "enterprise seo audit" -LocalFiles site_drop/about.html -AnswersFile answers.json -ExportEvidence .local_runtime/evidence.json -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -Keyword "enterprise seo audit" -SiteUrl https://example.com -EvidenceFile .local_runtime/evidence.json -OutputDir .local_runtime/pipeline_run -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Pipeline -HandoffFile silo-app/imported/page-loft-conversion-leeds.json -OutputDir .local_runtime/pipeline_handoff -Json

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Handoff -Project example-loft-and-garage-conversions.project -DryRun

.EXAMPLE
    pwsh -NoProfile -File scripts/Start-LocalSEOStack.ps1 -Mode Handoff -Project example-loft-and-garage-conversions.project -Priority high -OutputDir .local_runtime/articles -Go
#>
[CmdletBinding()]
param(
    [ValidateSet('Doctor', 'Check', 'Bridge', 'Serve', 'Status', 'TestFast', 'TestFull', 'Bundle', 'SiteAudit', 'ArticleGate', 'Interview', 'Pipeline', 'Handoff')]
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

    [string]$SiteUrl = '',

    [string]$Keyword = '',

    [string[]]$LocalFiles = @(),

    [string]$AnswersFile = '',

    [string]$EvidenceFile = '',

    [string]$HandoffFile = '',

    [string]$HandoffZip = '',

    [string]$HandoffPageId = '',

    [string]$ExportEvidence = '',

    [string]$VaultDir = '',

    [switch]$VerifyExtracted,

    [switch]$Crawl,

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

    [string]$RuntimeDir = '',

    [switch]$LiveLlm,

    [string]$LlmProxyUrl = '',

    [string]$Project = '',

    [string]$PageId = '',

    [ValidateSet('', 'high', 'medium', 'low')]
    [string]$Priority = '',

    [switch]$Go,

    [string]$Bucket = '',

    [string]$StateFile = ''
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
$interviewScript = Join-Path $scriptDir 'local_evidence_interview_cli.py'
$pipelineScript = Join-Path $scriptDir 'local_run_offline_pipeline.py'
$handoffScript = Join-Path $repoRoot 'waterfall-content-os\waterfall-content-os\scripts\search_silo_pages.py'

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
} elseif ($Mode -eq 'Interview') {
    if (-not (Test-Path -LiteralPath $interviewScript -PathType Leaf)) {
        throw "Local evidence interview script not found: $interviewScript"
    }
} elseif ($Mode -eq 'Pipeline') {
    if (-not (Test-Path -LiteralPath $pipelineScript -PathType Leaf)) {
        throw "Local offline pipeline script not found: $pipelineScript"
    }
} elseif ($Mode -eq 'Handoff') {
    if (-not (Test-Path -LiteralPath $handoffScript -PathType Leaf)) {
        throw "Search Silo handoff pages script not found: $handoffScript"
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
} elseif ($Mode -eq 'Interview') {
    [void]$cliArgs.Add($interviewScript)
    $resolvedSiteUrl = if (-not [string]::IsNullOrWhiteSpace($SiteUrl)) { $SiteUrl } else { $Url }
    if (-not [string]::IsNullOrWhiteSpace($resolvedSiteUrl)) {
        [void]$cliArgs.Add('--site-url')
        [void]$cliArgs.Add($resolvedSiteUrl)
    }
    if (-not [string]::IsNullOrWhiteSpace($Keyword)) {
        [void]$cliArgs.Add('--keyword')
        [void]$cliArgs.Add($Keyword)
    }
    $cleanLocalFiles = @($LocalFiles | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($cleanLocalFiles.Count -gt 0) {
        [void]$cliArgs.Add('--local-files')
        foreach ($lf in $cleanLocalFiles) {
            [void]$cliArgs.Add($lf)
        }
    }
    if ($Crawl.IsPresent) {
        [void]$cliArgs.Add('--crawl')
    }
    if (-not [string]::IsNullOrWhiteSpace($AnswersFile)) {
        [void]$cliArgs.Add('--answers-file')
        [void]$cliArgs.Add($AnswersFile)
    }
    if ($VerifyExtracted.IsPresent) {
        [void]$cliArgs.Add('--verify-extracted')
    }
    if (-not [string]::IsNullOrWhiteSpace($VaultDir)) {
        [void]$cliArgs.Add('--vault-dir')
        [void]$cliArgs.Add($VaultDir)
    }
    if (-not [string]::IsNullOrWhiteSpace($ExportEvidence)) {
        [void]$cliArgs.Add('--export-evidence')
        [void]$cliArgs.Add($ExportEvidence)
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
} elseif ($Mode -eq 'Pipeline') {
    if (-not [string]::IsNullOrWhiteSpace($HandoffFile) -and -not [string]::IsNullOrWhiteSpace($HandoffZip)) {
        throw 'Cannot specify both -HandoffFile and -HandoffZip when -Mode Pipeline is used.'
    }
    if (-not [string]::IsNullOrWhiteSpace($HandoffPageId) -and [string]::IsNullOrWhiteSpace($HandoffZip)) {
        throw '-HandoffPageId requires -HandoffZip when -Mode Pipeline is used.'
    }
    if ([string]::IsNullOrWhiteSpace($Keyword) -and [string]::IsNullOrWhiteSpace($HandoffFile) -and [string]::IsNullOrWhiteSpace($HandoffZip)) {
        throw 'Either -Keyword, -HandoffFile, or -HandoffZip is required when -Mode Pipeline is used.'
    }
    [void]$cliArgs.Add($pipelineScript)
    if (-not [string]::IsNullOrWhiteSpace($Keyword)) {
        [void]$cliArgs.Add('--keyword')
        [void]$cliArgs.Add($Keyword)
    }
    if (-not [string]::IsNullOrWhiteSpace($HandoffFile)) {
        [void]$cliArgs.Add('--handoff-file')
        [void]$cliArgs.Add($HandoffFile)
    }
    if (-not [string]::IsNullOrWhiteSpace($HandoffZip)) {
        [void]$cliArgs.Add('--handoff-zip')
        [void]$cliArgs.Add($HandoffZip.Trim())
        if (-not [string]::IsNullOrWhiteSpace($HandoffPageId)) {
            [void]$cliArgs.Add('--handoff-page-id')
            [void]$cliArgs.Add($HandoffPageId.Trim())
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($OutputDir)) {
        [void]$cliArgs.Add('--output-dir')
        [void]$cliArgs.Add($OutputDir)
    }
    foreach ($hf in $HtmlFile) {
        if (-not [string]::IsNullOrWhiteSpace($hf)) {
            [void]$cliArgs.Add('--html-file')
            [void]$cliArgs.Add($hf)
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($EvidenceFile)) {
        [void]$cliArgs.Add('--evidence-file')
        [void]$cliArgs.Add($EvidenceFile)
    }
    foreach ($lf in $LocalFiles) {
        if (-not [string]::IsNullOrWhiteSpace($lf)) {
            [void]$cliArgs.Add('--site-files')
            [void]$cliArgs.Add($lf)
        }
    }
    $resolvedTargetUrl = if (-not [string]::IsNullOrWhiteSpace($Url)) { $Url } else { $SiteUrl }
    if (-not [string]::IsNullOrWhiteSpace($resolvedTargetUrl)) {
        [void]$cliArgs.Add('--url')
        [void]$cliArgs.Add($resolvedTargetUrl)
    }
    if ($Json.IsPresent) {
        [void]$cliArgs.Add('--json')
    }
} elseif ($Mode -eq 'Handoff') {
    if ([string]::IsNullOrWhiteSpace($Project)) {
        throw '-Project is required when -Mode Handoff is used.'
    }
    if ($Go.IsPresent -and $DryRun.IsPresent) {
        throw 'Cannot specify both -Go and -DryRun in -Mode Handoff.'
    }

    [void]$cliArgs.Add($handoffScript)
    [void]$cliArgs.Add('run')
    [void]$cliArgs.Add($Project.Trim())

    if ($Go.IsPresent) {
        [void]$cliArgs.Add('--go')
    } else {
        [void]$cliArgs.Add('--dry-run')
    }
    if (-not [string]::IsNullOrWhiteSpace($PageId)) {
        [void]$cliArgs.Add('--page')
        [void]$cliArgs.Add($PageId.Trim())
    }
    if (-not [string]::IsNullOrWhiteSpace($Priority)) {
        [void]$cliArgs.Add('--priority')
        [void]$cliArgs.Add($Priority.Trim())
    }
    if (-not [string]::IsNullOrWhiteSpace($Bucket)) {
        [void]$cliArgs.Add('--bucket')
        [void]$cliArgs.Add($Bucket.Trim())
    }
    if (-not [string]::IsNullOrWhiteSpace($StateFile)) {
        [void]$cliArgs.Add('--state-file')
        [void]$cliArgs.Add($StateFile)
    }
    if (-not [string]::IsNullOrWhiteSpace($OutputDir)) {
        [void]$cliArgs.Add('--output-dir')
        [void]$cliArgs.Add($OutputDir)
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
    if ($LiveLlm.IsPresent) {
        [void]$cliArgs.Add('--live-llm')
    }
    if (-not [string]::IsNullOrWhiteSpace($LlmProxyUrl)) {
        [void]$cliArgs.Add('--llm-proxy-url')
        [void]$cliArgs.Add($LlmProxyUrl)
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
