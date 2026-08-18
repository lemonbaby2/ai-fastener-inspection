param(
    [string]$ServerUrl = "http://192.168.1.217:8877/",
    [switch]$NoDesktopShortcut
)

$ErrorActionPreference = "Stop"
$installDir = Join-Path $env:LOCALAPPDATA "Programs\GingerLab"
$startMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$desktopDir = [Environment]::GetFolderPath("Desktop")
$launcherSource = Join-Path $PSScriptRoot "launch_ginger_lab.cmd"
$launcherTarget = Join-Path $installDir "launch_ginger_lab.cmd"

if (-not (Test-Path -LiteralPath $launcherSource)) {
    throw "Launcher is missing: $launcherSource"
}

New-Item -ItemType Directory -Force -Path $installDir | Out-Null
Copy-Item -LiteralPath $launcherSource -Destination $launcherTarget -Force
Set-Content -LiteralPath (Join-Path $installDir "server_url.txt") -Value $ServerUrl -Encoding ASCII

$shell = New-Object -ComObject WScript.Shell
function New-GingerShortcut([string]$ShortcutPath) {
    $shortcut = $shell.CreateShortcut($ShortcutPath)
    $shortcut.TargetPath = $launcherTarget
    $shortcut.WorkingDirectory = $installDir
    $shortcut.Description = "Ginger + DGX Industrial Teaching Lab"
    $shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,137"
    $shortcut.Save()
}

New-GingerShortcut (Join-Path $startMenuDir "Ginger DGX Teaching Lab.lnk")
if (-not $NoDesktopShortcut) {
    New-GingerShortcut (Join-Path $desktopDir "Ginger DGX Teaching Lab.lnk")
}

Write-Host "Installed Ginger DGX Teaching Lab"
Write-Host "Server: $ServerUrl"
Write-Host "Location: $installDir"

