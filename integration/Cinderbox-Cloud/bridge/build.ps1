param([string]$Dotnet = (Join-Path $PSScriptRoot '..\..\.tools\dotnet\dotnet.exe'))
$ErrorActionPreference = 'Stop'
& $Dotnet run --project (Join-Path $PSScriptRoot 'tests/Bridge.Tests.csproj') --configuration Release
if ($LASTEXITCODE -ne 0) { throw 'CloudBridge core tests failed.' }
& $Dotnet build (Join-Path $PSScriptRoot 'Cinderbox.CloudBridge.csproj') --configuration Release
if ($LASTEXITCODE -ne 0) { throw 'CloudBridge build failed.' }
$out = Join-Path $PSScriptRoot 'artifacts'
New-Item -ItemType Directory -Force -Path $out | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'bin/Release/net10.0/Cinderbox.CloudBridge.dll') -Destination $out -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') -Destination $out -Force
$bridgePath = Join-Path $out 'Cinderbox.CloudBridge.dll'
$stream = [System.IO.File]::OpenRead($bridgePath)
$sha = [System.Security.Cryptography.SHA256]::Create()
try {
    $hash = [System.BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
    Write-Output ("SHA256 {0}  Cinderbox.CloudBridge.dll" -f $hash)
} finally {
    $stream.Dispose()
    $sha.Dispose()
}
