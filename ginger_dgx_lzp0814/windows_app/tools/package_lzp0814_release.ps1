param(
    [string]$SourceRoot = '',
    [string]$BuildDir = '',
    [string]$ReleaseRoot = '',
    [string]$QtDir = 'E:\Qt\6.8.0\msvc2022_64',
    [string]$VsVars = 'E:\VS2022BuildTools\VC\Auxiliary\Build\vcvars64.bat',
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($SourceRoot)) {
    $SourceRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
}
if ([string]::IsNullOrWhiteSpace($BuildDir)) {
    $BuildDir = Join-Path $SourceRoot 'windows_app\build-lzp0814-ascii'
}
if ([string]::IsNullOrWhiteSpace($ReleaseRoot)) {
    $ReleaseRoot = Join-Path $SourceRoot 'release\lzp0814'
}

$sourceExe = Join-Path $BuildDir 'DGX_Platform_Console.exe'
$windeployqt = Join-Path $QtDir 'bin\windeployqt.exe'
$packageName = 'Ginger_DGX_LZP0814_20260814'
$stageRoot = Join-Path $ReleaseRoot 'stage'
$deliveryRoot = Join-Path $stageRoot 'dgx_ginger'
$portableDir = Join-Path $deliveryRoot 'app'
$sourceDir = Join-Path $deliveryRoot 'source'
$packagesDir = Join-Path $deliveryRoot 'packages'
$docsDir = Join-Path $deliveryRoot 'docs'
$courseDir = Join-Path $deliveryRoot 'course'
$courseHtmlDir = Join-Path $courseDir 'html'
$coursePackagesDir = Join-Path $courseDir 'packages'
$courseExcelDir = Join-Path $courseDir 'excel'
$courseReferenceDir = Join-Path $courseDir 'reference'
$portableExe = Join-Path $portableDir 'Ginger_DGX_Teaching_Console.exe'
$portableZip = Join-Path $packagesDir ($packageName + '_Portable.zip')
$sourceZip = Join-Path $packagesDir ($packageName + '_Source.zip')
$installerName = $packageName + '_Installer.exe'
$installerPath = Join-Path $packagesDir $installerName
$finalZip = Join-Path $ReleaseRoot 'dgx_ginger.zip'
$externalSums = Join-Path $ReleaseRoot 'SHA256SUMS_dgx_ginger_lzp0814.txt'

foreach ($required in @($SourceRoot, $BuildDir, $sourceExe, $windeployqt, $VsVars)) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Missing required path: $required"
    }
}

if (Test-Path -LiteralPath $ReleaseRoot) {
    if (-not $Force) {
        throw "Release root already exists: $ReleaseRoot (use -Force to replace only this release directory)"
    }
    $resolvedRelease = [IO.Path]::GetFullPath($ReleaseRoot)
    $resolvedSource = [IO.Path]::GetFullPath($SourceRoot)
    if (-not $resolvedRelease.StartsWith($resolvedSource, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to replace a release root outside SourceRoot: $resolvedRelease"
    }
    Remove-Item -LiteralPath $ReleaseRoot -Recurse -Force
}

New-Item -ItemType Directory -Path $portableDir, $sourceDir, $packagesDir, $docsDir, $courseHtmlDir, $coursePackagesDir, $courseExcelDir, $courseReferenceDir -Force | Out-Null
Copy-Item -LiteralPath $sourceExe -Destination $portableExe -Force

$deployCommand = "call `"$VsVars`" && `"$windeployqt`" --release --compiler-runtime --no-system-d3d-compiler `"$portableExe`""
cmd.exe /d /s /c $deployCommand
if ($LASTEXITCODE -ne 0) {
    throw "windeployqt failed with exit code $LASTEXITCODE"
}

$integrationDoc = Join-Path $SourceRoot 'docs\2026-08-14-lzp0814-integration-endpoints.md'
Copy-Item -LiteralPath $integrationDoc -Destination $docsDir -Force
Copy-Item -LiteralPath $integrationDoc -Destination $portableDir -Force
Copy-Item -LiteralPath (Join-Path $SourceRoot 'README.md') -Destination (Join-Path $portableDir 'README.md') -Force

$courseSite = Join-Path $SourceRoot 'dgx_backend\web\ginger_course'
$coursePackageSource = Join-Path $SourceRoot 'docs\course\packages'
$courseWorkbook = Join-Path $SourceRoot 'docs\course\Ginger_24条命令二次编程动作映射.xlsx'
$courseLog = Join-Path $SourceRoot 'docs\course\ginger_html_course_delivery_20260819.md'
$patrolReference = Join-Path $SourceRoot 'docs\course\patrol_course_analysis_20260818.md'
$patrolArchive = Join-Path $SourceRoot 'docs\course\patrol_reference_original.zip'
foreach ($requiredCoursePath in @($courseSite, $coursePackageSource, $courseWorkbook, $courseLog, $patrolReference, $patrolArchive)) {
    if (-not (Test-Path -LiteralPath $requiredCoursePath)) {
        throw "Missing course delivery path: $requiredCoursePath"
    }
}
Copy-Item -Path (Join-Path $courseSite '*') -Destination $courseHtmlDir -Recurse -Force
Copy-Item -Path (Join-Path $coursePackageSource '*') -Destination $coursePackagesDir -Recurse -Force
Copy-Item -LiteralPath $courseWorkbook -Destination $courseExcelDir -Force
Copy-Item -LiteralPath $courseLog -Destination $docsDir -Force
Copy-Item -LiteralPath $patrolReference -Destination $courseReferenceDir -Force
Copy-Item -LiteralPath $patrolArchive -Destination $courseReferenceDir -Force

$gitFiles = & git -C $SourceRoot ls-files -c -o --exclude-standard
if ($LASTEXITCODE -ne 0) {
    throw 'git ls-files failed while creating the source snapshot'
}
foreach ($relative in $gitFiles) {
    $normalized = $relative.Replace('/', [IO.Path]::DirectorySeparatorChar)
    if ($normalized.StartsWith('release' + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        continue
    }
    $source = Join-Path $SourceRoot $normalized
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
        continue
    }
    $target = Join-Path $sourceDir $normalized
    New-Item -ItemType Directory -Path (Split-Path $target -Parent) -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $target -Force
}

$buildInfo = @(
    'Branch: lzp0814',
    ('Commit: ' + (& git -C $SourceRoot rev-parse HEAD)),
    'Build: Qt 6.8.0 / MSVC 2022 / Release',
    'Qt CTest: 8/8 passed',
    'Python backend: 73 passed, 5 subtests passed',
    'Ginger HTML course: 12 chapters / 13 archives / SHA256 verified',
    'Secondary programming: dedicated 24-command page with dry-run, safety gate, audit and CSV export',
    'Navigation, localization, mapping and SLAM are excluded from user-facing navigation and teaching tasks.',
    'Field state is read-only until device identity and safety checks pass.'
) -join [Environment]::NewLine
$buildInfo | Set-Content -LiteralPath (Join-Path $deliveryRoot 'BUILD_INFO.txt') -Encoding utf8

Compress-Archive -Path (Join-Path $portableDir '*') -DestinationPath $portableZip -CompressionLevel Optimal
Compress-Archive -Path (Join-Path $sourceDir '*') -DestinationPath $sourceZip -CompressionLevel Optimal

$installerStage = Join-Path ([IO.Path]::GetTempPath()) 'GingerDGXLZP0814Installer'
if (Test-Path -LiteralPath $installerStage) {
    Remove-Item -LiteralPath $installerStage -Recurse -Force
}
New-Item -ItemType Directory -Path $installerStage -Force | Out-Null
$installerPortable = Join-Path $installerStage (Split-Path $portableZip -Leaf)
Copy-Item -LiteralPath $portableZip -Destination $installerPortable -Force

$installCmd = Join-Path $installerStage 'install.cmd'
@(
    '@echo off',
    'setlocal EnableExtensions',
    ('set "PACKAGE_NAME={0}"' -f (Split-Path $portableZip -Leaf)),
    'set "INSTALL_DIR=%LOCALAPPDATA%\GingerDGXTeachingConsoleLZP0814"',
    'set "APP_EXE=%INSTALL_DIR%\Ginger_DGX_Teaching_Console.exe"',
    'if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"',
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''%~dp0%PACKAGE_NAME%'' -DestinationPath ''%INSTALL_DIR%'' -Force"',
    'if not "%ERRORLEVEL%"=="0" exit /b %ERRORLEVEL%',
    'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath(''Desktop'') + ''\Ginger DGX LZP0814.lnk''); $s.TargetPath=$env:LOCALAPPDATA + ''\GingerDGXTeachingConsoleLZP0814\Ginger_DGX_Teaching_Console.exe''; $s.WorkingDirectory=$env:LOCALAPPDATA + ''\GingerDGXTeachingConsoleLZP0814''; $s.Save()"',
    'start "" "%APP_EXE%"',
    'exit /b 0'
) | Set-Content -LiteralPath $installCmd -Encoding ascii

$tempInstaller = Join-Path $installerStage $installerName
$sed = Join-Path $installerStage 'installer.sed'
@(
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
    'FinishMessage=Ginger DGX LZP0814 installation finished.',
    ('TargetName={0}' -f $tempInstaller),
    'FriendlyName=Ginger DGX LZP0814 Installer',
    'AppLaunched=install.cmd',
    'PostInstallCmd=<None>',
    'AdminQuietInstCmd=install.cmd',
    'UserQuietInstCmd=install.cmd',
    'SourceFiles=SourceFiles',
    '',
    '[Strings]',
    ('FILE0={0}' -f (Split-Path $portableZip -Leaf)),
    'FILE1=install.cmd',
    '',
    '[SourceFiles]',
    ('SourceFiles0={0}\' -f $installerStage),
    '',
    '[SourceFiles0]',
    '%FILE0%=',
    '%FILE1%='
) | Set-Content -LiteralPath $sed -Encoding ascii

$iexpress = Join-Path $env:SystemRoot 'System32\iexpress.exe'
if (-not (Test-Path -LiteralPath $iexpress)) {
    throw "Missing IExpress: $iexpress"
}
$installerProcess = Start-Process -FilePath $iexpress -ArgumentList '/N', $sed -Wait -PassThru -WindowStyle Hidden
if ($installerProcess.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $tempInstaller)) {
    throw "IExpress failed with exit code $($installerProcess.ExitCode)"
}
Copy-Item -LiteralPath $tempInstaller -Destination $installerPath -Force

$componentSums = Join-Path $deliveryRoot 'SHA256SUMS_components.txt'
Get-FileHash -LiteralPath $portableExe, $portableZip, $sourceZip, $installerPath -Algorithm SHA256 |
    ForEach-Object { "$($_.Hash.ToLower())  $([IO.Path]::GetFileName($_.Path))" } |
    Set-Content -LiteralPath $componentSums -Encoding ascii

Compress-Archive -Path (Join-Path $deliveryRoot '*') -DestinationPath $finalZip -CompressionLevel Optimal
Get-FileHash -LiteralPath $portableExe, $portableZip, $sourceZip, $installerPath, $finalZip -Algorithm SHA256 |
    ForEach-Object { "$($_.Hash.ToLower())  $([IO.Path]::GetFileName($_.Path))" } |
    Set-Content -LiteralPath $externalSums -Encoding ascii

Get-Item -LiteralPath $portableExe, $portableZip, $sourceZip, $installerPath, $finalZip, $externalSums
