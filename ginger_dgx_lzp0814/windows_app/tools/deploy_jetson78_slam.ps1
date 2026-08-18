param(
    [string]$JetsonHost = "192.168.1.78",
    [string]$JetsonUser = "nvidia"
)

$ErrorActionPreference = "Stop"
$source = Resolve-Path "$PSScriptRoot\..\..\dgx_backend\fleet\jetson78_slam"
$sshOptions = @("-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL", "-o", "ConnectTimeout=5")

ssh @sshOptions "$JetsonUser@$JetsonHost" "echo connected; uname -m; free -h; df -h /"
if ($LASTEXITCODE -ne 0) { throw "Jetson SSH is unavailable; no files were changed." }

ssh @sshOptions "$JetsonUser@$JetsonHost" "mkdir -p /home/nvidia/ginger-edge-v9 /home/nvidia/ginger-edge-data/robot_02/maps /home/nvidia/ginger-edge-data/robot_02/logs"
scp @sshOptions -r $source "$JetsonUser@$JetsonHost`:/home/nvidia/ginger-edge-v9/"
ssh @sshOptions "$JetsonUser@$JetsonHost" "cd /home/nvidia/ginger-edge-v9/jetson78_slam && chmod +x *.sh && docker compose config && ./inventory_models.sh > /home/nvidia/ginger-edge-data/robot_02/model_inventory.tsv"

Write-Host "Files deployed. Build and start only after /scan, /odom and TF frame checks pass."
