$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$env:Path="$(Get-Location)\.venv\Scripts;$env:Path"
cmake -S . -B build/rt -G Ninja -DCMAKE_BUILD_TYPE=Release
if ($LASTEXITCODE){throw "configure failed"}
cmake --build build/rt
if ($LASTEXITCODE){throw "native build failed"}
if(Test-Path web/index.html){npm.cmd --prefix web run build
if ($LASTEXITCODE) {throw "web build failed"}}
