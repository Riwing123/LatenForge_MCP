# Link the reviewed repository skill so Codex can also discover it in other workspaces.
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\.agents\skills\latent-forge')).Path
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skills = Join-Path $homeDir 'skills'
$dest = Join-Path $skills 'latent-forge'
if (Test-Path -LiteralPath $dest) {
    $item = Get-Item -Force -LiteralPath $dest
    if ($item.LinkType -ne 'Junction' -or $item.Target -ne $source) {
        throw "Existing skill left unchanged: $dest"
    }
} else {
    if (!(Test-Path -LiteralPath $skills)) { New-Item -ItemType Directory -Path $skills | Out-Null }
    New-Item -ItemType Junction -Path $dest -Target $source | Out-Null
}
Write-Output "Latent Forge skill: $dest"
