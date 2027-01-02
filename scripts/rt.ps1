# Pinned RT profiles, Lensfun and Little CMS. CLI is for independent QA only.
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
function Save-VerifiedRuntime([string]$Url,[string]$File,[string]$Sum) {
    if (!(Test-Path -LiteralPath $File) -or (Get-FileHash -LiteralPath $File).Hash -ne $Sum) {
        curl.exe --retry 4 --retry-all-errors -fLsS $Url -o $File
        if ($LASTEXITCODE) {throw "Download failed: $Url"}
    }
    if ((Get-FileHash -LiteralPath $File).Hash -ne $Sum) {throw "Invalid SHA256: $File"}
}
New-Item -ItemType Directory -Path .runtime -Force | Out-Null
Save-VerifiedRuntime 'https://github.com/RawTherapee/RawTherapee/releases/download/5.13/RawTherapee_5.13_win64_x86_64_release.exe' '.runtime/RawTherapee-5.13.exe' 'd27df7ebde717c5efa114338a4b1cf1c426a439e5a1a92e142e87868cbe45383'
Save-VerifiedRuntime 'https://github.com/UserUnknownFactor/innoextract_win/releases/download/670/innoextract670.zip' '.runtime/inno.zip' '79b69b9b1fcd98f42ccd4b245efdf6a03bcfb674ba6af482f5a46891c9ed4d14'
Expand-Archive .runtime/inno.zip -DestinationPath .runtime/inno -Force
$tool=(Get-ChildItem .runtime/inno -Filter innoextract.exe -Recurse)[0]
& $tool.FullName -e -d .runtime/rawtherapee .runtime/RawTherapee-5.13.exe
if ($LASTEXITCODE -or !(Test-Path .runtime/rawtherapee/app/liblcms2-2.dll) -or !(Test-Path .runtime/rawtherapee/app/profiles)){throw 'RawTherapee setup failed'}
