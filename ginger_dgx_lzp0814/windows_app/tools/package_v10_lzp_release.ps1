param(
    [string]$SourceRoot = '',
    [string]$BuildDir = '',
    [string]$ReleaseRoot = '',
    [string]$AcceptanceRoot = '',
    [string]$QtDir = 'E:\Qt\6.8.0\msvc2022_64',
    [string]$VsVars = 'E:\VS2022BuildTools\VC\Auxiliary\Build\vcvars64.bat',
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($SourceRoot)) {
    $SourceRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
}
if ([string]::IsNullOrWhiteSpace($BuildDir)) {
    $BuildDir = Join-Path $SourceRoot 'windows_app\build-msvc-qt-v10-release'
}
$localRoot = $SourceRoot
if ([string]::IsNullOrWhiteSpace($ReleaseRoot)) {
    $ReleaseRoot = Join-Path $SourceRoot 'release\V10\final'
}
if ([string]::IsNullOrWhiteSpace($AcceptanceRoot)) {
    $ownerRoot = Split-Path $localRoot -Parent
    $workspaceRoot = Split-Path $ownerRoot -Parent
    $acceptFolder = 'app' + [char]0x9A8C + [char]0x6536
    $AcceptanceRoot = Join-Path $workspaceRoot (Join-Path $acceptFolder '2026.8.7')
}

$packageName = 'Ginger_DGX_OpenLab_V10_DualGinger_ModelEval_LZP_20260807'
$packageDir = Join-Path $ReleaseRoot $packageName
$sourceExe = Join-Path $BuildDir 'DGX_Platform_Console.exe'
$targetExe = Join-Path $packageDir 'Ginger_DGX_Teaching_Console.exe'

if (-not (Test-Path -LiteralPath $sourceExe)) {
    throw "Missing build output: $sourceExe"
}
if (-not (Test-Path -LiteralPath (Join-Path $QtDir 'bin\windeployqt.exe'))) {
    throw "Missing windeployqt: $QtDir"
}
if (-not (Test-Path -LiteralPath $VsVars)) {
    throw "Missing MSVC environment script: $VsVars"
}

New-Item -ItemType Directory -Path $ReleaseRoot, $AcceptanceRoot -Force | Out-Null
if (Test-Path -LiteralPath $packageDir) {
    if (-not $Force) {
        throw "Package directory already exists: $packageDir"
    }
    $resolvedPackage = [IO.Path]::GetFullPath($packageDir)
    $resolvedRelease = [IO.Path]::GetFullPath($ReleaseRoot)
    if (-not $resolvedPackage.StartsWith($resolvedRelease, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove path outside release root: $resolvedPackage"
    }
    Remove-Item -LiteralPath $packageDir -Recurse -Force
}
New-Item -ItemType Directory -Path $packageDir -Force | Out-Null
Copy-Item -LiteralPath $sourceExe -Destination $targetExe -Force

$deployCommand = "call `"$VsVars`" && `"$QtDir\bin\windeployqt.exe`" --release --compiler-runtime --no-system-d3d-compiler --no-opengl-sw `"$targetExe`""
cmd.exe /d /s /c $deployCommand
if ($LASTEXITCODE -ne 0) {
    throw "windeployqt failed with exit code $LASTEXITCODE"
}

$docsDir = Join-Path $packageDir 'docs'
$reportsDir = Join-Path $packageDir 'reports'
$sdkDir = Join-Path $packageDir 'sdk'
New-Item -ItemType Directory -Path $docsDir, $reportsDir -Force | Out-Null

$readme = Join-Path $SourceRoot 'windows_app\README_INTEGRATED_20260731.md'
if (Test-Path -LiteralPath $readme) {
    Copy-Item -LiteralPath $readme -Destination (Join-Path $packageDir 'README.md') -Force
}
$appDocs = Join-Path $SourceRoot 'windows_app\docs'
if (Test-Path -LiteralPath $appDocs) {
    Get-ChildItem -LiteralPath $appDocs -File |
        Where-Object { $_.Extension -in @('.md', '.xlsx', '.txt', '.docx') } |
        Copy-Item -Destination $docsDir -Force
    $wordDocs = Join-Path $appDocs 'word'
    if (Test-Path -LiteralPath $wordDocs) {
        Copy-Item -LiteralPath $wordDocs -Destination $docsDir -Recurse -Force
    }
}
$sdkSource = Join-Path $SourceRoot 'windows_app\sdk'
if (Test-Path -LiteralPath $sdkSource) {
    Copy-Item -LiteralPath $sdkSource -Destination $sdkDir -Recurse -Force
}
$reportSource = Join-Path $localRoot 'release\V10\reports'
if (Test-Path -LiteralPath $reportSource) {
    Copy-Item -Path (Join-Path $reportSource '*') -Destination $reportsDir -Force
}

$releaseLog = @(
    '# Ginger Lab V10 LZP 2026-08-07 Deploy Log',
    '',
    '## Completed',
    '- Fixed cross-device stale state, camera frame and LiDAR snapshot routing risk.',
    '- Fixed DeviceInfo.model compile error by using the real DeviceInfo.type field.',
    '- Added the algorithm header required by std::find_if in the HTTP platform gateway.',
    '- Updated the window title to Ginger Lab V10.',
    '- Added a V10 model evidence strip on the Models page.',
    '- Regenerated model and link evidence reports in HTML, Markdown and PNG formats.',
    '',
    '## Verification',
    '- Python backend tests: 40/40 passed.',
    '- Qt/MSVC Release build: passed.',
    '- Qt CTest: 8/8 passed.',
    '- DGX direction command regression: 8/8, mean in-service latency about 0.097 ms.',
    '',
    '## Field Facts',
    '- DGX 192.168.1.217:8877 is online.',
    '- This package verifies the DGX command service fix. Jetson .87/.78, live cameras and LiDAR still need stable field retest.',
    '- FAST-LIVO2, 3DGS and VLA closed-loop control must remain marked as shadow, offline or pending validation.',
    '',
    '## Next Acceptance',
    '- Validate robot 01/02 ping, SSH, state bridge, camera bridge, LiDAR /scan and /api/lidar/pointcloud.',
    '- Rebuild TensorRT engines on the target Jetson instead of copying DGX engines directly.',
    '- Record real RPLIDAR/camera rosbag data, then produce SLAM/RViz evidence screenshots.'
) -join [Environment]::NewLine
$releaseLog | Set-Content -LiteralPath (Join-Path $packageDir 'V10_LZP_20260807_deploy_log.md') -Encoding UTF8

$portableZip = Join-Path $ReleaseRoot ($packageName + '_Portable.zip')
$sourceStage = Join-Path $ReleaseRoot ($packageName + '_Source')
$sourceZip = Join-Path $ReleaseRoot ($packageName + '_Source.zip')
$fullZip = Join-Path $ReleaseRoot ($packageName + '_Full_Deliverables.zip')
foreach ($artifact in @($portableZip, $sourceStage, $sourceZip, $fullZip)) {
    if (Test-Path -LiteralPath $artifact) {
        if (-not $Force) {
            throw "Release artifact already exists: $artifact"
        }
        Remove-Item -LiteralPath $artifact -Recurse -Force
    }
}

Compress-Archive -Path (Join-Path $packageDir '*') -DestinationPath $portableZip -CompressionLevel Optimal

New-Item -ItemType Directory -Path $sourceStage -Force | Out-Null
$sourceItems = @(
    'windows_app\src',
    'windows_app\tests',
    'windows_app\tools',
    'windows_app\sdk',
    'windows_app\docs',
    'dgx_backend'
)
foreach ($name in $sourceItems) {
    $source = Join-Path $SourceRoot $name
    if (-not (Test-Path -LiteralPath $source)) {
        continue
    }
    $target = Join-Path $sourceStage $name
    New-Item -ItemType Directory -Path (Split-Path $target -Parent) -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
}
Copy-Item -LiteralPath (Join-Path $SourceRoot 'windows_app\CMakeLists.txt') -Destination (Join-Path $sourceStage 'windows_app') -Force
Compress-Archive -Path (Join-Path $sourceStage '*') -DestinationPath $sourceZip -CompressionLevel Optimal
Compress-Archive -Path $packageDir, $portableZip, $sourceZip -DestinationPath $fullZip -CompressionLevel Optimal

Copy-Item -LiteralPath $portableZip, $sourceZip, $fullZip -Destination $AcceptanceRoot -Force
Copy-Item -LiteralPath $packageDir -Destination $AcceptanceRoot -Recurse -Force

$desktopExe = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Ginger_DGX_OpenLab_V10_LZP_20260807.exe'
Copy-Item -LiteralPath $targetExe -Destination $desktopExe -Force

$installerName = 'Ginger_DGX_OpenLab_V10_LZP_20260807_Installer.exe'
$desktopInstaller = Join-Path ([Environment]::GetFolderPath('Desktop')) $installerName
$releaseInstaller = Join-Path $ReleaseRoot $installerName
$installerStage = Join-Path ([IO.Path]::GetTempPath()) 'GingerDGXV10InstallerPayload'
if (Test-Path -LiteralPath $installerStage) {
    Remove-Item -LiteralPath $installerStage -Recurse -Force
}
New-Item -ItemType Directory -Path $installerStage -Force | Out-Null
Copy-Item -LiteralPath $portableZip -Destination (Join-Path $installerStage (Split-Path $portableZip -Leaf)) -Force
$redist = Join-Path $SourceRoot 'windows_app\installer\exe_wrapper\payload\vc_redist.x64.exe'
if (Test-Path -LiteralPath $redist) {
    Copy-Item -LiteralPath $redist -Destination $installerStage -Force
}
$installCmd = Join-Path $installerStage 'install_ginger_dgx_console.cmd'
@(
    '@echo off',
    'setlocal EnableExtensions',
    ('set "PACKAGE_NAME={0}"' -f (Split-Path $portableZip -Leaf)),
    'set "INSTALL_DIR=%LOCALAPPDATA%\GingerDGXTeachingConsoleV10"',
    'set "APP_EXE=%INSTALL_DIR%\Ginger_DGX_Teaching_Console.exe"',
    'if exist "%~dp0vc_redist.x64.exe" start /wait "" "%~dp0vc_redist.x64.exe" /install /quiet /norestart',
    'if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"',
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''%~dp0%PACKAGE_NAME%'' -DestinationPath ''%INSTALL_DIR%'' -Force"',
    'if not "%ERRORLEVEL%"=="0" exit /b %ERRORLEVEL%',
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath(''Desktop'') + ''\Ginger DGX OpenLab V10.lnk''); $s.TargetPath=$env:LOCALAPPDATA + ''\GingerDGXTeachingConsoleV10\Ginger_DGX_Teaching_Console.exe''; $s.WorkingDirectory=$env:LOCALAPPDATA + ''\GingerDGXTeachingConsoleV10''; $s.Description=''Ginger DGX OpenLab V10''; $s.Save()"',
    'start "" "%APP_EXE%"',
    'exit /b 0'
) | Set-Content -LiteralPath $installCmd -Encoding ascii
$sed = Join-Path $installerStage 'installer.sed'
$sedLines = @(
    '[Version]',
    'Class=IEXPRESS',
    'SEDVersion=3',
    '',
    '[Options]',
    'PackagePurpose=InstallApp',
    'ShowInstallProgramWindow=0',
    'HideExtractAnimation=1',
    'UseLongFileName=1',
    'InsideCompressed=0',
    'CAB_FixedSize=0',
    'CAB_ResvCodeSigning=0',
    'RebootMode=N',
    'InstallPrompt=',
    'DisplayLicense=',
    'FinishMessage=Ginger DGX OpenLab V10 installation finished.',
    ('TargetName={0}' -f $desktopInstaller),
    'FriendlyName=Ginger DGX OpenLab V10 Installer',
    'AppLaunched=install_ginger_dgx_console.cmd',
    'PostInstallCmd=<None>',
    'AdminQuietInstCmd=install_ginger_dgx_console.cmd',
    'UserQuietInstCmd=install_ginger_dgx_console.cmd',
    'SourceFiles=SourceFiles',
    '',
    '[Strings]',
    ('FILE0={0}' -f (Split-Path $portableZip -Leaf)),
    'FILE1=install_ginger_dgx_console.cmd',
    '',
    '[SourceFiles]',
    ('SourceFiles0={0}\' -f $installerStage),
    '',
    '[SourceFiles0]',
    '%FILE0%=',
    '%FILE1%='
)
if (Test-Path -LiteralPath (Join-Path $installerStage 'vc_redist.x64.exe')) {
    $stringsIndex = $sedLines.IndexOf('FILE1=install_ginger_dgx_console.cmd')
    $sedLines[$stringsIndex] = 'FILE1=vc_redist.x64.exe'
    $sedLines = $sedLines[0..$stringsIndex] + @('FILE2=install_ginger_dgx_console.cmd') + $sedLines[($stringsIndex + 1)..($sedLines.Count - 1)]
    $sourceIndex = $sedLines.IndexOf('%FILE1%=')
    $sedLines = $sedLines[0..$sourceIndex] + @('%FILE2%=') + $sedLines[($sourceIndex + 1)..($sedLines.Count - 1)]
}
$sedLines | Set-Content -LiteralPath $sed -Encoding ascii
$iexpress = Join-Path $env:SystemRoot 'System32\iexpress.exe'
if (Test-Path -LiteralPath $iexpress) {
    $process = Start-Process -FilePath $iexpress -ArgumentList '/N', $sed -Wait -PassThru
    if ($process.ExitCode -eq 0 -and (Test-Path -LiteralPath $desktopInstaller)) {
        Copy-Item -LiteralPath $desktopInstaller -Destination $releaseInstaller -Force
        Copy-Item -LiteralPath $releaseInstaller -Destination $AcceptanceRoot -Force
    }
}

Get-FileHash -LiteralPath $portableZip, $sourceZip, $fullZip -Algorithm SHA256 |
    ForEach-Object { "$($_.Hash.ToLower())  $([IO.Path]::GetFileName($_.Path))" } |
    Set-Content -LiteralPath (Join-Path $AcceptanceRoot 'SHA256SUMS_V10_LZP_20260807.txt') -Encoding ascii

$items = @($portableZip, $sourceZip, $fullZip, $targetExe, $desktopExe)
if (Test-Path -LiteralPath $releaseInstaller) {
    $items += $releaseInstaller
}
Get-Item -LiteralPath $items
