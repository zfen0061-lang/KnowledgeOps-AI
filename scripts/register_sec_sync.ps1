[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidatePattern('^[\w.@-]+$')][string]$Owner = 'default',
    [string]$DataDir,
    [string]$TaskName = 'KnowledgeOps AI SEC Sync',
    [ValidateRange(1, 24)][int]$EveryHours = 1,
    [ValidateRange(1, 50)][int]$PerForm = 8,
    [switch]$Include8K
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $project '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $runtime)) { throw 'Install the Python 3.10 environment first. See docs/QUICKSTART.md.' }
if ($DataDir -and ![IO.Path]::IsPathRooted($DataDir)) { throw 'Use an absolute application data path.' }
$scriptFile = Join-Path $PSScriptRoot 'run_sec_sync.ps1'
$actionArgs = '-NoProfile -NonInteractive -File "{0}" -Owner {1} -PerForm {2}' -f $scriptFile, $Owner, $PerForm
if ($DataDir) { $actionArgs += ' -DataDir "{0}"' -f $DataDir }
if ($Include8K) { $actionArgs += ' -Include8K' }
if (!$PSCmdlet.ShouldProcess($TaskName, "Register SEC sync for $Owner every $EveryHours hour(s)")) { return }
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    throw "A task named '$TaskName' already exists. Choose a new name or update it in Task Scheduler."
}
$action = New-ScheduledTaskAction -Execute (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -Argument $actionArgs -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours $EveryHours)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal
