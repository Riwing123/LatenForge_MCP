# Stop only the service belonging to this studio. Wait for any exports before running.
param([switch]$Previous)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8='1'
$info=(& .\.venv\Scripts\python.exe .\photocore.py doctor | ConvertFrom-Json)
$expected=if ($Previous) {'data\Studio.pcore'} else {'data\Studio-RT.pcore'}
if ($LASTEXITCODE -or $info.project -ne (Join-Path $PSScriptRoot $expected)) {throw "No matching studio"}
if ($Previous -and $info.develop.engine -eq 'RawTherapee') {throw 'Expected the previous studio'}
$server=Get-CimInstance Win32_Process -Filter ('ProcessId='+[int]$info.pid)
if ($server.Name -eq 'python.exe' -and $server.CommandLine -match '\-m app\.server\s*$') {
    Stop-Process -Id $server.ProcessId
} else {throw 'Cannot verify process identity'}
