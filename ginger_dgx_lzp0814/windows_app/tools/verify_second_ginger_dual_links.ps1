param(
    [string]$WiredInterfaceAlias = "",
    [string]$WiredSourceIp = "192.168.88.1",
    [string]$WiredRobotIp = "192.168.88.2",
    [string]$WifiInterfaceAlias = "WLAN",
    [string]$WifiSourceIp = "192.168.0.100",
    [string]$WifiRobotIp = "192.168.1.241",
    [int]$TimeoutMs = 500,
    [switch]$SkipPorts
)

$ErrorActionPreference = "Continue"

function Test-PingFrom {
    param([string]$Source, [string]$Target, [int]$WaitMs)
    $out = ping.exe -S $Source -n 1 -w $WaitMs $Target 2>$null
    return [bool](@($out | Select-String -Pattern 'TTL='))
}
function Test-PortFrom {
    param([string]$Source, [string]$Target, [int]$Port, [int]$WaitMs)
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $client.Client.Bind([System.Net.IPEndPoint]::new([System.Net.IPAddress]::Parse($Source), 0))
        $task = $client.ConnectAsync($Target, $Port)
        return [bool]($task.Wait($WaitMs) -and $client.Connected)
    } catch { return $false } finally { $client.Dispose() }
}

$wiredAdapter = if ($WiredInterfaceAlias) { Get-NetAdapter -Name $WiredInterfaceAlias -ErrorAction SilentlyContinue } else {
    Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' -and $_.InterfaceDescription -match 'Realtek.*(GbE|Ethernet)' } | Select-Object -First 1
}
$wifiAdapter = Get-NetAdapter -Name $WifiInterfaceAlias -ErrorAction SilentlyContinue
$wiredPing = Test-PingFrom $WiredSourceIp $WiredRobotIp $TimeoutMs
$wifiPing = Test-PingFrom $WifiSourceIp $WifiRobotIp $TimeoutMs
$wiredPorts = @{}; $wifiPorts = @{}
if (-not $SkipPorts) {
    foreach ($port in @(22, 8765, 8766, 8767)) {
        $wiredPorts["$port"] = Test-PortFrom $WiredSourceIp $WiredRobotIp $port $TimeoutMs
        $wifiPorts["$port"] = Test-PortFrom $WifiSourceIp $WifiRobotIp $port $TimeoutMs
    }
}
$portGate = $SkipPorts -or (($wiredPorts.Values | Where-Object { $_ }).Count -gt 0 -and ($wifiPorts.Values | Where-Object { $_ }).Count -gt 0)
$pass = [bool]($wiredAdapter -and $wifiAdapter -and $wiredPing -and $wifiPing -and $portGate)
$result = [pscustomobject]@{
    CheckedAt = (Get-Date).ToString('o')
    Wired = [pscustomobject]@{ Adapter = $wiredAdapter.Name; Source = $WiredSourceIp; Target = $WiredRobotIp; Ping = $wiredPing; Ports = $wiredPorts }
    WiFi = [pscustomobject]@{ Adapter = $wifiAdapter.Name; Source = $WifiSourceIp; Target = $WifiRobotIp; Ping = $wifiPing; Ports = $wifiPorts }
    GatePassed = $pass
    NextStep = if ($pass) { 'Both paths passed; perform bridge, camera, lidar and safety acceptance before enabling robot_02.' } else { 'Do not enable robot_02; inspect power, cable, DHCP lease, Wi-Fi MAC reservation and ROS bridge.' }
}
$result | Format-List
if (-not $pass) { exit 1 }
