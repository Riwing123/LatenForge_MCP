$ErrorActionPreference='Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
function Save-Verified([string]$Url,[string]$File,[string]$Sum) {
  if (!(Test-Path -LiteralPath $File)) {
    curl.exe --retry 4 --retry-all-errors -fLsS $Url -o $File
  }
  if ((Get-FileHash -LiteralPath $File).Hash -ne $Sum) {throw "Invalid SHA256: $File"}
}
Save-Verified 'https://github.com/darktable-org/darktable/releases/download/release-5.8.0/darktable-5.8.0-win64.exe' .runtime/dt.exe '0ae2931bd4b073a044d310b8d3e4b9499f772ab93b0c9b40fa7275ea6d0a5b89'
Save-Verified 'https://github.com/UserUnknownFactor/innoextract_win/releases/download/670/innoextract670.zip' .runtime/inno.zip '79b69b9b1fcd98f42ccd4b245efdf6a03bcfb674ba6af482f5a46891c9ed4d14'
Expand-Archive .runtime/inno.zip -DestinationPath .runtime/inno -Force
$exe=(Get-ChildItem .runtime/inno -Filter innoextract.exe -Recurse)[0]
& $exe.FullName -e -d .runtime/darktable .runtime/dt.exe
