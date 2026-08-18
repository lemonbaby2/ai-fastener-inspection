param(
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
$Root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$BuildDir = Join-Path $Root 'build-msvc-qt-rainclassroom'
$ReleaseRoot = Join-Path $Root 'release'
$PackageName = 'Ginger_DGX_RainClassroom_20260801'
$PackageDir = Join-Path $ReleaseRoot $PackageName
$PortableZip = Join-Path $ReleaseRoot 'Ginger_DGX_RainClassroom_Portable_20260801.zip'
$QtDir = 'E:\Qt\6.8.0\msvc2022_64'
$VsVars = 'E:\VS2022BuildTools\VC\Auxiliary\Build\vcvars64.bat'
$SourceExe = Join-Path $BuildDir 'DGX_Platform_Console.exe'
$TargetExe = Join-Path $PackageDir 'Ginger_DGX_Teaching_Console.exe'

if (-not (Test-Path -LiteralPath $SourceExe)) {
    throw "Build output not found: $SourceExe"
}
if (Test-Path -LiteralPath $PackageDir) {
    if (-not $Force) { throw "Release directory already exists: $PackageDir" }
    $resolved = [System.IO.Path]::GetFullPath($PackageDir)
    if (-not $resolved.StartsWith([System.IO.Path]::GetFullPath($ReleaseRoot), [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove path outside release root: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
if (Test-Path -LiteralPath $PortableZip) {
    if (-not $Force) { throw "Portable ZIP already exists: $PortableZip" }
    Remove-Item -LiteralPath $PortableZip -Force
}

New-Item -ItemType Directory -Path $PackageDir -Force | Out-Null
Copy-Item -LiteralPath $SourceExe -Destination $TargetExe

$deployCommand = "call `"$VsVars`" && `"$QtDir\bin\windeployqt.exe`" --release --compiler-runtime --no-system-d3d-compiler --no-opengl-sw `"$TargetExe`""
cmd.exe /d /s /c $deployCommand
if ($LASTEXITCODE -ne 0) { throw "windeployqt failed with exit code $LASTEXITCODE" }

$docsDir = Join-Path $PackageDir 'docs'
New-Item -ItemType Directory -Path $docsDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Root 'README_INTEGRATED_20260731.md') -Destination (Join-Path $PackageDir 'README.md')
Get-ChildItem -LiteralPath (Join-Path $Root 'docs') -File | Where-Object {
    $_.Extension -in @('.md', '.xlsx')
} | Copy-Item -Destination $docsDir
if (Test-Path -LiteralPath (Join-Path $Root 'docs\word')) {
    Copy-Item -LiteralPath (Join-Path $Root 'docs\word') -Destination $docsDir -Recurse
}

Copy-Item -LiteralPath (Join-Path $Root 'docs\launch_readme.txt') -Destination $PackageDir

Compress-Archive -Path (Join-Path $PackageDir '*') -DestinationPath $PortableZip -CompressionLevel Optimal

$PayloadDir = Join-Path $Root 'installer\exe_wrapper\payload'
New-Item -ItemType Directory -Path $PayloadDir -Force | Out-Null
Copy-Item -LiteralPath $PortableZip -Destination (Join-Path $PayloadDir 'Ginger_DGX_RainClassroom_Portable_20260801.zip') -Force
Copy-Item -LiteralPath (Join-Path $Root 'installer\exe_wrapper\install_ginger_dgx_console.cmd') -Destination $PayloadDir -Force

Write-Output $PackageDir
Write-Output $PortableZip
