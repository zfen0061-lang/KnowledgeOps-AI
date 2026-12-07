param(
    [ValidatePattern('^[\w.@-]+$')][string]$Owner = 'default',
    [string]$DataDir,
    [ValidateRange(1, 50)][int]$PerForm = 8,
    [switch]$Include8K,
    [switch]$Status,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $runtime)) { throw 'Install the Python 3.10 environment first. See docs/QUICKSTART.md.' }
$env:PYTHONPATH = "$project;$project\libs\kotaemon;$project\libs\ktem"
$env:PYTHONUTF8 = '1'
if ($DataDir) { $env:KH_APP_DATA_DIR = $DataDir }
$cliArgs = @('scripts/sync_filings.py', '--owner', $Owner, '--per-form', "$PerForm")
if ($Status) {
    $cliArgs += '--status'
} else {
    $cliArgs += @('--import-filings', '--forms', '10-K', '10-Q')
    if ($Include8K) { $cliArgs += '8-K' }
    if ($Force) { $cliArgs += '--force' }
}
Push-Location -LiteralPath $project
try {
    & $runtime -u @cliArgs
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
