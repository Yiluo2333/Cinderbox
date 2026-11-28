param(
    [string]$SourceApk = (Join-Path $PSScriptRoot '..\Cinderbox-v0.8.1.apk')
)
$ErrorActionPreference = 'Stop'
$pythonCommand = Get-Command python -ErrorAction Stop
& $pythonCommand.Source (Join-Path $PSScriptRoot 'tools\build_host.py') --source $SourceApk
if ($LASTEXITCODE -ne 0) { throw "Host build failed (exit $LASTEXITCODE)." }
