param([switch]$Force)

$ErrorActionPreference = 'Stop'
$Root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$BuildDir = Join-Path $Root 'build-msvc-qt-rainclassroom'
$ReleaseRoot = Join-Path $Root 'release'
$PackageName = 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_20260805_v6'
$PackageDir = Join-Path $ReleaseRoot $PackageName
$PortableZip = Join-Path $ReleaseRoot 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_Portable_20260805_v6.zip'
$InstallerName = 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_20260805_v6_Installer.exe'
$DesktopInstaller = Join-Path ([Environment]::GetFolderPath('Desktop')) $InstallerName
$ReleaseInstaller = Join-Path $ReleaseRoot $InstallerName
$QtDir = 'E:\Qt\6.8.0\msvc2022_64'
$VsVars = 'E:\VS2022BuildTools\VC\Auxiliary\Build\vcvars64.bat'
$SourceExe = Join-Path $BuildDir 'DGX_Platform_Console.exe'
$TargetExe = Join-Path $PackageDir 'Ginger_DGX_Teaching_Console.exe'

if (-not (Test-Path -LiteralPath $SourceExe)) { throw "Build output not found: $SourceExe" }
foreach ($target in @($PackageDir, $PortableZip, $ReleaseInstaller, $DesktopInstaller)) {
    if (-not (Test-Path -LiteralPath $target)) { continue }
    if (-not $Force) { throw "Release artifact already exists: $target" }
    $resolved = [System.IO.Path]::GetFullPath($target)
    $releasePrefix = [System.IO.Path]::GetFullPath($ReleaseRoot)
    $desktopPrefix = [System.IO.Path]::GetFullPath([Environment]::GetFolderPath('Desktop'))
    if (-not ($resolved.StartsWith($releasePrefix, [System.StringComparison]::OrdinalIgnoreCase) -or
              $resolved.StartsWith($desktopPrefix, [System.StringComparison]::OrdinalIgnoreCase))) {
        throw "Refusing to replace artifact outside release or desktop: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

New-Item -ItemType Directory -Path $PackageDir -Force | Out-Null
Copy-Item -LiteralPath $SourceExe -Destination $TargetExe
$deployCommand = "call `"$VsVars`" && `"$QtDir\bin\windeployqt.exe`" --release --compiler-runtime --no-system-d3d-compiler --no-opengl-sw `"$TargetExe`""
cmd.exe /d /s /c $deployCommand
if ($LASTEXITCODE -ne 0) { throw "windeployqt failed with exit code $LASTEXITCODE" }

$docsDir = Join-Path $PackageDir 'docs'
New-Item -ItemType Directory -Path $docsDir -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $Root 'README_INTEGRATED_20260731.md') -Destination (Join-Path $PackageDir 'README.md')
Get-ChildItem -LiteralPath (Join-Path $Root 'docs') -File | Where-Object { $_.Extension -in @('.md', '.xlsx', '.txt') } | Copy-Item -Destination $docsDir
if (Test-Path -LiteralPath (Join-Path $Root 'docs\word')) { Copy-Item -LiteralPath (Join-Path $Root 'docs\word') -Destination $docsDir -Recurse }
Copy-Item -LiteralPath (Join-Path $Root 'sdk') -Destination (Join-Path $PackageDir 'sdk') -Recurse
Copy-Item -LiteralPath (Join-Path $Root 'docs\launch_readme.txt') -Destination $PackageDir
Compress-Archive -Path (Join-Path $PackageDir '*') -DestinationPath $PortableZip -CompressionLevel Optimal

$StageDir = Join-Path ([System.IO.Path]::GetTempPath()) 'GingerDGXInstallerPayload'
New-Item -ItemType Directory -Path $StageDir -Force | Out-Null
Copy-Item -LiteralPath $PortableZip -Destination (Join-Path $StageDir (Split-Path $PortableZip -Leaf)) -Force
Copy-Item -LiteralPath (Join-Path $Root 'installer\exe_wrapper\install_ginger_dgx_console.cmd') -Destination $StageDir -Force
$Redist = Join-Path $Root 'installer\exe_wrapper\payload\vc_redist.x64.exe'
if (-not (Test-Path -LiteralPath $Redist)) { throw "VC++ runtime missing: $Redist" }
Copy-Item -LiteralPath $Redist -Destination $StageDir -Force

$Sed = Join-Path $Root 'installer\exe_wrapper\Ginger_DGX_Teaching_Console_Installer.sed'
$process = Start-Process -FilePath "$env:SystemRoot\System32\iexpress.exe" -ArgumentList '/N', $Sed -Wait -PassThru
if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $DesktopInstaller)) {
    throw "IExpress installer build failed with exit code $($process.ExitCode)"
}
Copy-Item -LiteralPath $DesktopInstaller -Destination $ReleaseInstaller -Force

Write-Output $PackageDir
Write-Output $PortableZip
Write-Output $ReleaseInstaller
Write-Output $DesktopInstaller
