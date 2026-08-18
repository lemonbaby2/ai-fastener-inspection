$ErrorActionPreference = 'Stop'

$appRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$workspaceRoot = [IO.Path]::GetFullPath((Join-Path $appRoot '..'))
$dashboardRoot = Join-Path $workspaceRoot 'dgx_backend'
$releaseRoot = Join-Path $appRoot 'release'
$stage = Join-Path $releaseRoot 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_Source_20260805_v5'
$sourceZip = Join-Path $releaseRoot 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_Source_20260805_v5.zip'

if (Test-Path -LiteralPath $sourceZip) {
    throw "Source ZIP already exists; refusing to replace it: $sourceZip"
}

New-Item -ItemType Directory -Path (Join-Path $stage 'windows_app') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $stage 'dgx_backend') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $stage 'logs') -Force | Out-Null

foreach ($name in @('src', 'include', 'tests', 'tools', 'installer', 'sdk', 'docs')) {
    $source = Join-Path $appRoot $name
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination (Join-Path $stage 'windows_app') -Recurse -Force
    }
}
foreach ($name in @('CMakeLists.txt', 'README_INTEGRATED_20260731.md')) {
    $source = Join-Path $appRoot $name
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination (Join-Path $stage 'windows_app') -Force
    }
}

foreach ($name in @('web', 'orchestrator', 'model', 'fleet', 'navigation', 'slam', 'reconstruction', 'tests', 'jetson', 'robot_side', 'original_v32', 'docs')) {
    $source = Join-Path $dashboardRoot $name
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination (Join-Path $stage 'dgx_backend') -Recurse -Force
    }
}
foreach ($name in @('app.py', 'config.json', 'requirements.txt', 'README.md')) {
    $source = Join-Path $dashboardRoot $name
    if (Test-Path -LiteralPath $source) {
        Copy-Item -LiteralPath $source -Destination (Join-Path $stage 'dgx_backend') -Force
    }
}

$dailyLog = Get-ChildItem -LiteralPath (Join-Path $appRoot 'docs') -Filter '2026-08-05*RPLIDAR*Jetson*.md' |
    Select-Object -First 1
if ($dailyLog) {
    Copy-Item -LiteralPath $dailyLog.FullName -Destination (Join-Path $stage 'logs')
}
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $sourceZip -CompressionLevel Optimal

$artifacts = @(
    (Join-Path $releaseRoot 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_20260805_v5_Installer.exe'),
    (Join-Path $releaseRoot 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_Portable_20260805_v5.zip'),
    $sourceZip,
    (Join-Path $workspaceRoot 'release\ginger-jetson-edge-source-20260805.tar.gz'),
    (Join-Path $workspaceRoot 'release\ros-humble-ros-base-jammy-arm64-20260805.tar.gz')
)
$hashFile = Join-Path $releaseRoot 'SHA256SUMS_RPLIDAR_JETSON_20260805_v5.txt'
$rows = foreach ($file in $artifacts) {
    if (Test-Path -LiteralPath $file) {
        $hash = Get-FileHash -LiteralPath $file -Algorithm SHA256
        "$($hash.Hash.ToLower())  $([IO.Path]::GetFileName($file))"
    }
}
$rows | Set-Content -LiteralPath $hashFile -Encoding ascii
Get-Item -LiteralPath ($artifacts + $hashFile) -ErrorAction SilentlyContinue |
    Select-Object FullName, Length, LastWriteTime
