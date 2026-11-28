param([switch]$SkipTests)
$ErrorActionPreference = 'Stop'
$moduleRoot = $PSScriptRoot
$jdkBin = Join-Path (Split-Path (Split-Path $moduleRoot -Parent) -Parent) '.tools/jdk-17.0.21.1+2/bin'
$javac = Join-Path $jdkBin 'javac.exe'
$java = Join-Path $jdkBin 'java.exe'
$jar = Join-Path $jdkBin 'jar.exe'
if (-not (Test-Path -LiteralPath $javac)) { throw "Bundled JDK not found: $javac" }
$mainOutput = Join-Path $moduleRoot 'build/main-classes'
$testOutput = Join-Path $moduleRoot 'build/test-classes'
New-Item -ItemType Directory -Force -Path $mainOutput,$testOutput | Out-Null
$mainSources = Get-ChildItem -LiteralPath (Join-Path $moduleRoot 'src/main/java') -Filter '*.java' -Recurse | Select-Object -ExpandProperty FullName
& $javac --release 11 -encoding UTF-8 -d $mainOutput $mainSources
if ($LASTEXITCODE -ne 0) { throw 'Core compilation failed' }
& $jar --create --file (Join-Path $moduleRoot 'build/cloud-core.jar') -C $mainOutput .
if ($LASTEXITCODE -ne 0) { throw 'Core JAR creation failed' }
if (-not $SkipTests) {
    $testSources = Get-ChildItem -LiteralPath (Join-Path $moduleRoot 'src/test/java') -Filter '*.java' -Recurse | Select-Object -ExpandProperty FullName
    & $javac --release 11 -encoding UTF-8 -cp $mainOutput -d $testOutput $testSources
    if ($LASTEXITCODE -ne 0) { throw 'Test compilation failed' }
    & $java -cp ($mainOutput + [IO.Path]::PathSeparator + $testOutput) com.sync.cinderbox.cloud.core.CloudSyncCoreTest
    if ($LASTEXITCODE -ne 0) { throw 'Core tests failed' }
}
Write-Output (Join-Path $moduleRoot 'build/cloud-core.jar')
