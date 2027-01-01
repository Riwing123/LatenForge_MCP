# Build upstream RT in its own tree. No linking into the Python or LF renderer process.
param([int]$Jobs=5,[string]$Prefix='',[switch]$LocalPackages)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$root=(Get-Location).Path
$build="$root\.runtime\rt-build"
New-Item -ItemType Directory -Path $build -Force | Out-Null
$env:TEMP=$build
$env:TMP=$build
if (!$Prefix) {$Prefix="$build\ucrt64"}
if ($LocalPackages) {
    if ($Prefix -ne "$build\ucrt64") {throw 'Local packages need the project-local prefix.'}
    foreach ($line in Get-Content -LiteralPath "$PSScriptRoot\rt-worker-packages.sha256") {
        if ($line -notmatch '^([a-f0-9]{64})  (mingw-w64-ucrt-x86_64-[a-zA-Z0-9._+-]+\.pkg\.tar\.zst)$') {throw 'Invalid RT dependency lock entry.'}
        $checksum=$Matches[1]
        $name=$Matches[2]
        $path=Join-Path $build $name
        if (!(Test-Path -LiteralPath $path)) {
            curl.exe -fLsS --retry 3 "https://repo.msys2.org/mingw/ucrt64/$name" -o $path
            if ($LASTEXITCODE){throw "MSYS2 download failed for $name"}
        }
        if ((Get-FileHash -LiteralPath $path).Hash -ne $checksum){throw "Unexpected SHA256 for $name"}
        tar.exe -xf $path -C $build 'ucrt64/'
        if ($LASTEXITCODE){throw "MSYS2 extraction failed for $name"}
    }
}
$env:Path="$root\.venv\Scripts;C:\msys64\ucrt64\bin;$Prefix\bin;$env:Path"
$env:PKG_CONFIG_PATH="$Prefix\lib\pkgconfig;$Prefix\share\pkgconfig;C:\msys64\ucrt64\lib\pkgconfig"
$archive='.runtime/rt-5.13.tar.gz'
if (!(Test-Path $archive)) {
    curl.exe -fLsS --retry 3 'https://codeload.github.com/RawTherapee/RawTherapee/tar.gz/refs/tags/5.13' -o $archive
    if ($LASTEXITCODE){throw 'RT source download failed'}
}
if ((Get-FileHash $archive).Hash -ne '09C7A1E1AD39CF1FE178A3A8E392FB0426E81C540106937801E54549E3567EA4'){throw 'Unexpected RT source archive'}
$src='.runtime/RawTherapee-5.13'
if (!(Test-Path "$src/rtengine/rtengine.h")) {
    tar.exe -xzf $archive -C .runtime
    if ($LASTEXITCODE){throw 'RT source extraction failed'}
}
# Only replace the CLI entry point in the build copy. Use upstream CLI dependencies and flags.
Copy-Item -LiteralPath native/rt_worker.cc -Destination "$src/rtgui/main-cli.cc" -Force
(Get-Item "$src/rtgui/main-cli.cc").LastWriteTime=Get-Date
cmake.exe -S $src -B "$build/cmake" -G Ninja -DCMAKE_BUILD_TYPE=Release -DWITH_SYSTEM_FMT=ON -DWITH_JXL=OFF -DBUILD_BUNDLE=ON "-DCMAKE_PREFIX_PATH=$($Prefix.Replace('\','/'));C:/msys64/ucrt64" "-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG" -DWITH_SYSTEM_LIBRAW=ON
if ($LASTEXITCODE){throw 'RT configuration failed. See docs/rawtherapee.md for MSYS2 dependencies.'}
cmake.exe --build "$build/cmake" --target rth-cli -j $Jobs
if ($LASTEXITCODE){throw 'RT worker build failed'}
Copy-Item -LiteralPath "$build/cmake/rtgui/rawtherapee-cli.exe" -Destination "$build/lf-rt-worker.exe" -Force
