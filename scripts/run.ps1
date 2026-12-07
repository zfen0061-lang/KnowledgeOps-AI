param([switch]$LocalModel, [switch]$Demo, [int]$Port = 7860, [int]$LocalModelPort = 8085)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $project '.venv\Scripts\python.exe'
$modelProcess = $null
Push-Location $project
try {
    if (!(Test-Path -LiteralPath $runtime)) { throw 'Install the Python 3.10 environment first. See docs/QUICKSTART.md.' }
    $env:PYTHONPATH = "$project\libs\kotaemon;$project\libs\ktem"
    $env:PYTHONUTF8 = '1'
    $env:NO_PROXY = ("$env:NO_PROXY,localhost,127.0.0.1,::1").Trim(',')
    $env:GRADIO_SERVER_NAME = '127.0.0.1'
    $env:GRADIO_SERVER_PORT = [string]$Port
    if ($Demo) {
        $env:KH_ACCESS_MODE = 'local'
        $env:USE_LOW_LLM_REQUESTS = 'true'
    }
    if ($LocalModel) {
        $modelDir = Join-Path (Split-Path -Parent $project) 'work'
        $server = Join-Path $modelDir 'llama\llama-server.exe'
        $weights = 'Qwen2.5-1.5B-Instruct-Q4_K_M.gguf'
        if (!(Test-Path -LiteralPath $server) -or !(Test-Path -LiteralPath (Join-Path $modelDir $weights))) {
            throw 'Local demo model files are missing. See docs/QUICKSTART.md.'
        }
        $modelProcess = Start-Process -FilePath $server -WorkingDirectory $modelDir -WindowStyle Hidden -PassThru `
            -ArgumentList @('-m', $weights, '--alias', 'qwen2.5-1.5b-instruct', '--host', '127.0.0.1', '--port', $LocalModelPort, '-c', '8192', '-t', '6', '--parallel', '1')
        $env:LOCAL_CHAT_BASE_URL = "http://127.0.0.1:$LocalModelPort/v1"
        $env:LOCAL_CHAT_MODEL = 'qwen2.5-1.5b-instruct'
    }
    & $runtime app.py
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally {
    if ($modelProcess -and !$modelProcess.HasExited) { Stop-Process -Id $modelProcess.Id }
    Pop-Location
}
