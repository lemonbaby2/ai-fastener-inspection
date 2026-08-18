$ErrorActionPreference = 'Stop'

$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$source = $repo
$release = Join-Path $repo 'release\20260805-rplidar-jetson-v6'
$stage = Join-Path $release '_stage_complete_v7'
$zip = Join-Path $release 'Ginger_DGX_OpenLab_RPLIDAR_Jetson_Complete_Source_20260805_v7.zip'

if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
New-Item -ItemType Directory -Path $stage -Force | Out-Null
$sourceStage = Join-Path $stage 'datarobot_app'
New-Item -ItemType Directory -Path $sourceStage -Force | Out-Null
# Runtime logs, local media and incomplete local builds are intentionally
# excluded. Robocopy handles long paths and partially-created build objects
# more predictably than recursive Copy-Item.
$null = robocopy $source $sourceStage /E /NFL /NDL /NJH /NJS /NP `
    /XD (Join-Path $source '.git') `
        (Join-Path $source 'release') `
        (Join-Path $source 'dgx_backend\data') `
        (Join-Path $source 'windows_app\build-msvc-qt-rainclassroom') `
        (Join-Path $source 'windows_app\build-msvc-qt') `
        (Join-Path $source 'windows_app\build') `
        (Join-Path $source 'windows_app\_stage') `
        (Join-Path $source 'windows_app\__pycache__') `
        (Join-Path $source 'dgx_backend\__pycache__') `
        (Join-Path $source 'dgx_backend\.pytest_cache') `
    /XF '*.pyc' '*.obj' '*.pdb' '*.ilk' '*.exe' '*.zip'
if ($LASTEXITCODE -gt 7) { throw "robocopy failed with exit code $LASTEXITCODE" }

Get-ChildItem -LiteralPath $release -File |
    Where-Object { $_.Extension -in @('.md', '.docx', '.xlsx') -and $_.Name -notlike '*交付清单*' } |
    Copy-Item -Destination $stage -Force

Get-ChildItem -LiteralPath $stage -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip -CompressionLevel Optimal
$hash = Get-FileHash -LiteralPath $zip -Algorithm SHA256
"$($hash.Hash.ToLower())  $([IO.Path]::GetFileName($zip))" | Set-Content -LiteralPath (Join-Path $release 'SHA256SUMS_COMPLETE_V7.txt') -Encoding ascii
Remove-Item -LiteralPath $stage -Recurse -Force
Get-Item -LiteralPath $zip
