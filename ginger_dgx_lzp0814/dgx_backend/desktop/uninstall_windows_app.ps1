$ErrorActionPreference = "Stop"
$installDir = Join-Path $env:LOCALAPPDATA "Programs\GingerLab"
$startMenuShortcut = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Ginger DGX Teaching Lab.lnk"
$desktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "Ginger DGX Teaching Lab.lnk"

Remove-Item -LiteralPath $startMenuShortcut -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $desktopShortcut -Force -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $installDir) {
    $resolved = (Resolve-Path -LiteralPath $installDir).Path
    $expected = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "Programs\GingerLab"))
    if ($resolved -ne $expected) { throw "Refusing to remove unexpected path: $resolved" }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
Write-Host "Uninstalled Ginger DGX Teaching Lab"

