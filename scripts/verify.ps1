# Run optional integration tests on a separate QA port with a pre-seeded studio.
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$env:PYTHONUTF8='1'
$env:TEMP=(Get-Item .runtime).FullName
$env:TMP=$env:TEMP
$py=(Get-Item .venv\Scripts\python.exe).FullName
& $py -m pytest -q
if ($LASTEXITCODE) {throw 'Engine tests failed'}
& $py -m scripts.mcp_smoke
if ($LASTEXITCODE) {throw 'MCP test failed'}
py.exe -3.12 -u -m scripts.rt_e2e
if ($LASTEXITCODE) {throw 'RT development UI failed'}
py.exe -3.12 -u -m scripts.color_e2e
if ($LASTEXITCODE) {throw 'Color management UI failed'}
py.exe -3.12 -u -m scripts.prompts_e2e
if ($LASTEXITCODE) {throw 'Prompt manager failed'}
py.exe -3.12 -u -m scripts.e2e
if ($LASTEXITCODE) {throw 'Browser QA failed'}
py.exe -3.12 -u -m scripts.design_e2e
if ($LASTEXITCODE) {throw 'Agent design UI failed'}
py.exe -3.12 -u -m scripts.bridge_e2e
if ($LASTEXITCODE) {throw 'Bridge and canvas QA failed'}
py.exe -3.12 -u -m scripts.portrait_e2e
if ($LASTEXITCODE) {throw 'Portrait picker QA failed'}
py.exe -3.12 -u -m scripts.concurrent_e2e
if ($LASTEXITCODE) {throw 'Concurrent chat and gallery QA failed'}
py.exe -3.12 -u -m scripts.live_e2e
if ($LASTEXITCODE) {throw 'Live studio QA failed'}
& $py -m scripts.exchange_smoke
if ($LASTEXITCODE) {throw 'Patch import failed'}
Write-Output 'PASS'
