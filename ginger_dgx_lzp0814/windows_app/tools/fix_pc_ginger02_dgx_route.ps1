param(
    [string]$DgxIp = "192.168.1.217",
    [string]$WifiAlias = "WLAN",
    [switch]$Persistent
)

$ErrorActionPreference = "Stop"
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this script from an elevated PowerShell window."
}
$wifi = Get-NetIPConfiguration -InterfaceAlias $WifiAlias
$gateway = $wifi.IPv4DefaultGateway.NextHop
if (-not $gateway) { throw "No IPv4 gateway found on $WifiAlias." }
$ifIndex = $wifi.InterfaceIndex
$prefix = "$DgxIp/32"
Get-NetRoute -DestinationPrefix $prefix -ErrorAction SilentlyContinue |
    Where-Object { $_.InterfaceIndex -ne $ifIndex -or $_.NextHop -ne $gateway } |
    Remove-NetRoute -Confirm:$false -ErrorAction SilentlyContinue
if (-not (Get-NetRoute -DestinationPrefix $prefix -InterfaceIndex $ifIndex -ErrorAction SilentlyContinue)) {
    $store = if ($Persistent) { "PersistentStore" } else { "ActiveStore" }
    New-NetRoute -DestinationPrefix $prefix -InterfaceIndex $ifIndex -NextHop $gateway -RouteMetric 1 -PolicyStore $store | Out-Null
}
Write-Host "DGX host route: $prefix via $gateway on $WifiAlias (ifIndex $ifIndex)"
Test-NetConnection $DgxIp -Port 22 -InformationLevel Detailed |
    Select-Object RemoteAddress,RemotePort,InterfaceAlias,SourceAddress,TcpTestSucceeded | Format-List
