param(
    [string]$DgxIp = "192.168.1.217",
    [string]$GingerIp = "192.168.1.240",
    [string]$PhoneWifiIp = "192.168.0.108"
)

$ErrorActionPreference = "Continue"

Write-Host "=== PC Network Interfaces ==="
Get-NetIPConfiguration |
    Select-Object InterfaceAlias, InterfaceDescription, IPv4Address, IPv4DefaultGateway |
    Format-List

Write-Host "=== ICMP Ping ==="
foreach ($ip in @($DgxIp, $GingerIp, $PhoneWifiIp, "192.168.1.1")) {
    $ok = Test-Connection -ComputerName $ip -Count 2 -Quiet
    [pscustomobject]@{ Target = $ip; Ping = $ok }
}

Write-Host "=== TCP Ports ==="
$checks = @(
    [pscustomobject]@{ Name = "DGX SSH"; Host = $DgxIp; Port = 22 },
    [pscustomobject]@{ Name = "DGX Dashboard 8877"; Host = $DgxIp; Port = 8877 },
    [pscustomobject]@{ Name = "Ginger State Bridge 8767"; Host = $GingerIp; Port = 8767 },
    [pscustomobject]@{ Name = "Ginger Original Web 8765"; Host = $GingerIp; Port = 8765 },
    [pscustomobject]@{ Name = "Ginger SSH"; Host = $GingerIp; Port = 22 },
    [pscustomobject]@{ Name = "Phone HTTP 8767"; Host = $PhoneWifiIp; Port = 8767 },
    [pscustomobject]@{ Name = "Phone Wireless ADB 5555"; Host = $PhoneWifiIp; Port = 5555 }
)

$portResults = @()
foreach ($c in $checks) {
    $open = Test-NetConnection -ComputerName $c.Host -Port $c.Port -InformationLevel Quiet -WarningAction SilentlyContinue
    $portResults += [pscustomobject]@{ Name = $c.Name; Host = $c.Host; Port = $c.Port; TcpOpen = $open }
}
$portResults | Format-Table -AutoSize

Write-Host "=== HTTP Health ==="
$urls = @(
    "http://$DgxIp`:8877/",
    "http://$DgxIp`:8877/api/health",
    "http://$GingerIp`:8767/health",
    "http://$GingerIp`:8765/",
    "http://$PhoneWifiIp`:8767/health"
)

$httpResults = @()
foreach ($u in $urls) {
    try {
        $r = Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 5
        $head = $r.Content.Substring(0, [Math]::Min(160, $r.Content.Length))
        $httpResults += [pscustomobject]@{ Url = $u; Status = $r.StatusCode; Length = $r.Content.Length; Head = $head }
    } catch {
        $httpResults += [pscustomobject]@{ Url = $u; Status = "ERR"; Length = 0; Head = $_.Exception.Message }
    }
}
$httpResults | Format-List

Write-Host "=== Installed Windows App ==="
$appRoot = Join-Path $env:LOCALAPPDATA "GingerDGXTeachingConsole"
$appExe = Join-Path $appRoot "DGX_Platform_Console.exe"
$qtGui = Join-Path $appRoot "Qt6Gui.dll"
[pscustomobject]@{
    AppRoot = $appRoot
    AppExeExists = Test-Path $appExe
    Qt6GuiExists = Test-Path $qtGui
    DesktopShortcut = Test-Path (Join-Path ([Environment]::GetFolderPath("Desktop")) "Ginger DGX Teaching Console.lnk")
} | Format-List
