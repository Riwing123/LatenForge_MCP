# Windows x64. Creates local runtime only. Rebuild with PhotoCore closed.
param([switch]$Cuda,[switch]$CliOnly)
$ErrorActionPreference='Stop'
if ($CliOnly) {Write-Warning 'The CLI-only setting is obsolete. Building the required native RT engine.'}
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Path .runtime -Force | Out-Null
$env:TEMP=(Get-Item .runtime).FullName
$env:TMP=$env:TEMP
$env:PIP_CACHE_DIR=Join-Path $env:TEMP 'pip'
$env:npm_config_cache=Join-Path $env:TEMP 'npm'
$env:PYTHONUTF8='1'
if (Test-Path -LiteralPath 'C:\msys64\ucrt64\bin\g++.exe') {
    $env:Path='C:\msys64\ucrt64\bin;'+$env:Path
}
foreach ($program in 'py.exe','npm.cmd','c++.exe','curl.exe') {
    Get-Command $program -ErrorAction Stop | Out-Null
}
if (!(Test-Path .venv\Scripts\python.exe)) {
    py.exe -3.12 -m venv .venv
    if ($LASTEXITCODE) {throw 'Python 3.12 required'}
}
$py=(Get-Item .venv\Scripts\python.exe).FullName
if ($env:ALL_PROXY -like 'socks*') {
    $wheel='.runtime\PySocks-1.7.1-py3-none-any.whl'
    if (!(Test-Path $wheel)) {
        curl.exe -fsSL --retry 3 --retry-all-errors 'https://files.pythonhosted.org/packages/8d/59/b4572118e098ac8e46e399a1dd0f2d85403ce8bbaad9ec79373ed6badaf9/PySocks-1.7.1-py3-none-any.whl' -o $wheel
    }
    if ((Get-FileHash $wheel).Hash -ne '2725bd0a9925919b9b51739eea5f9e2bae91e83288108a9ad338b2e3a4435ee5') {throw 'Proxy wheel verification failed'}
    & $py -m pip install --no-index $wheel
    if ($LASTEXITCODE) {throw 'SOCKS proxy setup failed'}
}
& $py -m pip install -r requirements.lock
if ($LASTEXITCODE) {throw 'pip install failed'}
& $py -m pip check
if ($LASTEXITCODE) {throw 'pip check failed'}
if ($Cuda -and !(Test-Path .runtime\cuda\onnxruntime\__init__.py)) {
    & $py -m scripts.fetch_cuda
    if ($LASTEXITCODE) {throw 'CUDA setup failed'}
}
npm.cmd --prefix web ci
if ($LASTEXITCODE) {throw 'npm ci failed'}
if (!(Test-Path .runtime/rawtherapee/app/liblcms2-2.dll) -or !(Test-Path .runtime/rawtherapee/app/profiles)) {
    & "$PSScriptRoot/rt.ps1"
}
if (!(Test-Path .runtime/rt-build/lf-rt-engine.exe)) {
    & "$PSScriptRoot/build_rt_worker.ps1" -LocalPackages
}
& $py -m scripts.models
if ($LASTEXITCODE) {throw 'Model download or verification failed'}
& "$PSScriptRoot\build.ps1"
& $py -m pytest -q
if ($LASTEXITCODE) {throw 'test failed'}
