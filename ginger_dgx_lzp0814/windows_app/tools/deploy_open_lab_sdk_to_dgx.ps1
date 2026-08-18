$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$SdkRoot = Join-Path $ProjectRoot "sdk\python"
$DgxTarget = "nvidia@192.168.1.217:/home/nvidia/ginger-course-platform/sdk/python/"

Write-Host "Deploying Ginger open-lab SDK to DGX..."
Write-Host "Source: $SdkRoot"
Write-Host "Target: $DgxTarget"

ssh -o BatchMode=yes nvidia@192.168.1.217 "mkdir -p /home/nvidia/ginger-course-platform/sdk/python"
scp -o BatchMode=yes -r "$SdkRoot\*" $DgxTarget

Write-Host "Done. On DGX:"
Write-Host "  cd /home/nvidia/ginger-course-platform/sdk/python"
Write-Host "  python3 examples/week_voice_actions_demo.py"
