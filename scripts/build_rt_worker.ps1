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
# Pin the PP3 version to the verified upstream tarball. Otherwise CMake
# picks up the enclosing PhotoCore repository's Git description.
$release=Join-Path $root "$src/ReleaseInfo.cmake"
[IO.File]::WriteAllText($release,'set(GIT_DESCRIBE "5.13")',[Text.UTF8Encoding]::new($false))
# In the pinned build copy, let RT's own PP3 reader accept an in-memory
# Glib::KeyFile. Keep file loading for RT's bundled profiles. The separate
# official executable used for offline parity checks stays unmodified.
$params=Join-Path $root "$src/rtengine/procparams.cc"
$code=[IO.File]::ReadAllText($params)
if (!$code.Contains('extern const char* lf_worker_profile;')) {
    $loader='if \(!Glib::file_test\(fname, Glib::FILE_TEST_EXISTS\) \|\|\s*!keyFile.load_from_file\(fname\)\) \{'
    if ([regex]::Matches($code,$loader).Count -ne 1) {throw 'RT 5.13 profile loader changed'}
    $replacement=@'
extern const char* lf_worker_profile;
        if (lf_worker_profile && fname == "lf-memory.pp3"
            ? !keyFile.load_from_data(lf_worker_profile)
            : (!Glib::file_test(fname, Glib::FILE_TEST_EXISTS) || !keyFile.load_from_file(fname))) {
'@
    [IO.File]::WriteAllText($params,[regex]::Replace($code,$loader,$replacement),[Text.UTF8Encoding]::new($false))
}
$code=[IO.File]::ReadAllText($params)
if (!$code.Contains('extern std::string lf_expanded_profile;')) {
    $writer='error1 = write(fname, sPParams);'
    if (!$code.Contains($writer)) {throw 'RT 5.13 profile writer changed'}
    $replacement=@'
extern std::string lf_expanded_profile;
    if (fname == "lf-expanded.pp3" && fname2.empty()) {
        lf_expanded_profile = sPParams.raw();
        return 0;
    }
    error1 = write(fname, sPParams);
'@
    [IO.File]::WriteAllText($params,$code.Replace($writer,$replacement),[Text.UTF8Encoding]::new($false))
}
# The preview only listens for monitor pixels. Output-profile analysis is used
# by RT's histogram, vectorscope and waveform listeners, none of which we set.
$coordinator=Join-Path $root "$src/rtengine/improccoordinator.cc"
$code=[IO.File]::ReadAllText($coordinator)
$analysis='workimg = ipf.lab2rgb(nprevl, 0, 0, pW, pH, params->icm);'
if (!$code.Contains($analysis)) {throw 'RT 5.13 analysis buffer changed'}
if (!$code.Contains("if (hListener) $analysis")) {
    [IO.File]::WriteAllText($coordinator,$code.Replace($analysis,"if (hListener) $analysis"),[Text.UTF8Encoding]::new($false))
}
# Link against the upstream headless target's dependencies. The target has
# our own main and never parses an upstream CLI command line.
$targets=Join-Path $root "$src/rtgui/CMakeLists.txt"
$code=[IO.File]::ReadAllText($targets)
$target='set_target_properties(rth-cli PROPERTIES OUTPUT_NAME lf-rt-engine)'
if (!$code.Contains($target)) {
    $old='set_target_properties(rth-cli PROPERTIES OUTPUT_NAME rawtherapee-cli)'
    if (!$code.Contains($old)) {throw 'RT 5.13 headless target changed'}
    [IO.File]::WriteAllText($targets,$code.Replace($old,$target),[Text.UTF8Encoding]::new($false))
}
Copy-Item -LiteralPath native/rt_worker.cc -Destination "$src/rtgui/main-cli.cc" -Force
(Get-Item "$src/rtgui/main-cli.cc").LastWriteTime=Get-Date
cmake.exe -S $src -B "$build/cmake" -G Ninja -DCMAKE_BUILD_TYPE=Release -DWITH_SYSTEM_FMT=ON -DWITH_JXL=OFF -DBUILD_BUNDLE=ON "-DCMAKE_PREFIX_PATH=$($Prefix.Replace('\','/'));C:/msys64/ucrt64" "-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG" -DWITH_SYSTEM_LIBRAW=ON
if ($LASTEXITCODE){throw 'RT configuration failed. See docs/rawtherapee.md for MSYS2 dependencies.'}
cmake.exe --build "$build/cmake" --target rth-cli -j $Jobs
if ($LASTEXITCODE){throw 'RT worker build failed'}
Copy-Item -LiteralPath "$build/cmake/rtgui/lf-rt-engine.exe" -Destination "$build/lf-rt-engine.exe" -Force
