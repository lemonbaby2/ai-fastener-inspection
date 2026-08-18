param(
    [string]$DgxHost = "192.168.1.217",
    [string]$DgxUser = "nvidia",
    [string]$RobotIp = "192.168.1.200",
    [string]$StateRoot = "$env:ProgramData\GingerDGX\robot_02"
)

$ErrorActionPreference = "Stop"
if (-not (Test-NetConnection $RobotIp -Port 22 -InformationLevel Quiet -WarningAction SilentlyContinue)) {
    throw "robot_02 SSH is unavailable at $RobotIp:22"
}
if (-not (Test-NetConnection $DgxHost -Port 22 -InformationLevel Quiet -WarningAction SilentlyContinue)) {
    throw "DGX SSH is unavailable at $DgxHost:22. Run fix_pc_ginger02_dgx_route.ps1 as Administrator first."
}
New-Item -ItemType Directory -Path $StateRoot -Force | Out-Null
$pidFile = Join-Path $StateRoot "reverse-tunnel.pid"
$logFile = Join-Path $StateRoot "reverse-tunnel.log"
if (Test-Path $pidFile) {
    $oldPid = [int](Get-Content -Raw $pidFile)
    $old = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
    if ($old -and $old.ProcessName -eq "ssh") { Write-Host "robot_02 tunnel already running (PID $oldPid)"; exit 0 }
}
$args = @(
    "-NT", "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
    "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3",
    "-E", $logFile,
    "-R", "127.0.0.1:8822:$RobotIp`:22",
    "-R", "127.0.0.1:8865:$RobotIp`:8765",
    "-R", "127.0.0.1:8866:$RobotIp`:8766",
    "-R", "127.0.0.1:8867:$RobotIp`:8767",
    "$DgxUser@$DgxHost"
)
$process = Start-Process -FilePath "$env:WINDIR\System32\OpenSSH\ssh.exe" -ArgumentList $args -WindowStyle Hidden -PassThru
$process.Id | Set-Content -Encoding ASCII $pidFile
Start-Sleep -Seconds 2
if ($process.HasExited) { throw "Reverse tunnel exited early. Read $logFile" }
Write-Host "robot_02 reverse tunnel started (PID $($process.Id)); DGX loopback ports: 8822, 8865, 8866, 8867."
