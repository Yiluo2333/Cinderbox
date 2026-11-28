$ErrorActionPreference = 'Stop'
$Python = Get-Command python -ErrorAction Stop
& $Python.Source (Join-Path $PSScriptRoot 'tools/build_cloud.py') @args
if ($LASTEXITCODE -ne 0) { throw "Cloud build failed ($LASTEXITCODE)" }
