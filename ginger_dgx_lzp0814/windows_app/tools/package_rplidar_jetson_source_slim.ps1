$ErrorActionPreference = 'Stop'

$appRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$workspaceRoot = [IO.Path]::GetFullPath((Join-Path $appRoot '..'))
$dashboardRoot = Join-Path $workspaceRoot 'dgx_backend'
$releaseRoot = Join-Path $appRoot 'release'
$stage = Join-Path $releaseRoot 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_Source_Slim_20260805_v6'
$sourceZip = "$stage.zip"
if (Test-Path -LiteralPath $sourceZip) {
    throw "Slim source ZIP already exists: $sourceZip"
}

$appStage = Join-Path $stage 'windows_app'
$dashboardStage = Join-Path $stage 'dgx_backend'
New-Item -ItemType Directory -Path $appStage, $dashboardStage -Force | Out-Null

foreach ($name in @('src', 'include', 'tests', 'sdk')) {
    $source = Join-Path $appRoot $name
    if (Test-Path -LiteralPath $source) { Copy-Item -LiteralPath $source -Destination $appStage -Recurse -Force }
}
New-Item -ItemType Directory -Path (Join-Path $appStage 'tools'), (Join-Path $appStage 'installer') -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $appRoot 'tools') -File |
    Where-Object { $_.Extension -in @('.ps1', '.bat', '.py', '.sh') } |
    Copy-Item -Destination (Join-Path $appStage 'tools') -Force
$installerRoot = Join-Path $appRoot 'installer'
$installerStage = Join-Path $appStage 'installer'
Get-ChildItem -LiteralPath $installerRoot -Recurse -File |
    Where-Object { $_.Extension -in @('.cmd', '.sed', '.aip', '.md', '.txt') } |
    ForEach-Object {
        $relativePath = $_.FullName.Substring($installerRoot.Length).TrimStart([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
        $destination = Join-Path $installerStage $relativePath
        New-Item -ItemType Directory -Path (Split-Path $destination -Parent) -Force | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $destination -Force
    }
Copy-Item -LiteralPath (Join-Path $appRoot 'CMakeLists.txt') -Destination $appStage
Copy-Item -LiteralPath (Join-Path $appRoot 'README_INTEGRATED_20260731.md') -Destination $appStage

foreach ($name in @('orchestrator', 'model', 'fleet', 'navigation', 'slam', 'reconstruction', 'tests', 'jetson', 'robot_side', 'original_v32')) {
    Copy-Item -LiteralPath (Join-Path $dashboardRoot $name) -Destination $dashboardStage -Recurse -Force
}
New-Item -ItemType Directory -Path (Join-Path $dashboardStage 'web'), (Join-Path $dashboardStage 'web\vendor'), (Join-Path $dashboardStage 'docs') -Force | Out-Null
foreach ($name in @('app.js', 'course_20_weeks.json', 'course_52_weeks.json', 'index.html', 'manifest.webmanifest', 'overrides.css', 'styles.css')) {
    Copy-Item -LiteralPath (Join-Path $dashboardRoot "web\$name") -Destination (Join-Path $dashboardStage 'web')
}
$lucideSource = Join-Path $dashboardRoot 'web\vendor\lucide.min.js'
if (Test-Path -LiteralPath $lucideSource) {
    Copy-Item -LiteralPath $lucideSource -Destination (Join-Path $dashboardStage 'web\vendor')
} else {
    Write-Warning 'web/vendor/lucide.min.js is an ignored runtime bundle and has not been restored; the slim source package will omit it.'
}
Get-ChildItem -LiteralPath (Join-Path $dashboardRoot 'docs') -File |
    Where-Object { $_.Extension -in @('.md', '.txt', '.json') } |
    Copy-Item -Destination (Join-Path $dashboardStage 'docs')
foreach ($name in @('app.py', 'config.json', 'requirements.txt', 'README.md')) {
    $source = Join-Path $dashboardRoot $name
    if (Test-Path -LiteralPath $source) { Copy-Item -LiteralPath $source -Destination $dashboardStage }
}

Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $sourceZip -CompressionLevel Optimal
$hash = Get-FileHash -LiteralPath $sourceZip -Algorithm SHA256
"$($hash.Hash.ToLower())  $([IO.Path]::GetFileName($sourceZip))" |
    Set-Content -LiteralPath (Join-Path $releaseRoot 'SHA256SUMS_RPLIDAR_JETSON_SOURCE_SLIM_20260805_v6.txt') -Encoding ascii
Get-Item -LiteralPath $sourceZip
