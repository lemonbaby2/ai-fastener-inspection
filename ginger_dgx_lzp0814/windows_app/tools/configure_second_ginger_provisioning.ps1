param(
    [ValidateSet("Plan", "ApplyTemporary", "Restore")]
    [string]$Mode = "Plan",
    [string]$InterfaceAlias = "",
    [string]$PcProvisionIp = "192.168.88.1",
    [int]$PrefixLength = 24,
    [string]$RobotWiredIp = "192.168.88.2",
    [string]$BackupPath = "$env:ProgramData\GingerDGX\second-ginger-network.json"
)

$ErrorActionPreference = "Stop"

function Assert-IPv4([string]$Address) {
    $parsed = $null
    if (-not [System.Net.IPAddress]::TryParse($Address, [ref]$parsed) -or $parsed.AddressFamily -ne 'InterNetwork') { throw "Invalid IPv4 address: $Address" }
}
Assert-IPv4 $PcProvisionIp
Assert-IPv4 $RobotWiredIp

$adapter = $null
if ($InterfaceAlias) { $adapter = Get-NetAdapter -Name $InterfaceAlias -ErrorAction SilentlyContinue }
if (-not $adapter) {
    $adapter = Get-NetAdapter -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq 'Up' -and $_.InterfaceDescription -match 'Realtek.*(GbE|Ethernet)' } |
        Select-Object -First 1
}
if (-not $adapter) { throw "An active physical Realtek RJ45 adapter was not found. Pass -InterfaceAlias explicitly." }
$InterfaceAlias = $adapter.Name
if ($adapter.Status -ne 'Up') { throw "RJ45 adapter '$InterfaceAlias' is not Up (status: $($adapter.Status))." }
$ifIndex = [int]$adapter.ifIndex
$existing = @(Get-NetIPAddress -InterfaceIndex $ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object IPAddress, PrefixLength, AddressState)
$route = Get-NetRoute -InterfaceIndex $ifIndex -DestinationPrefix "$RobotWiredIp/32" -ErrorAction SilentlyContinue | Select-Object DestinationPrefix, NextHop, RouteMetric, PolicyStore

if ($Mode -eq 'Plan') {
    [pscustomobject]@{
        Mode = $Mode; Interface = $InterfaceAlias; IfIndex = $ifIndex; Status = $adapter.Status
        ExistingIPv4 = ($existing | ConvertTo-Json -Compress)
        PlannedPcIp = "$PcProvisionIp/$PrefixLength"; ProbeTarget = $RobotWiredIp
        Note = "This does not create DHCP. It creates a temporary host route so a known/static robot address can be probed without changing WLAN routing."
    } | Format-List
    exit 0
}

if ($Mode -eq 'Restore') {
    if (Test-Path $BackupPath) {
        $saved = Get-Content -Raw $BackupPath | ConvertFrom-Json
        if ($saved.AddedAddress) { Remove-NetIPAddress -InterfaceIndex $ifIndex -IPAddress $saved.AddedAddress -Confirm:$false -ErrorAction SilentlyContinue }
        if ($saved.DestinationPrefix) { Remove-NetRoute -InterfaceIndex $ifIndex -DestinationPrefix $saved.DestinationPrefix -NextHop $saved.NextHop -Confirm:$false -ErrorAction SilentlyContinue }
        Remove-Item -LiteralPath $BackupPath -Force
        Write-Host "Restored temporary provisioning changes on '$InterfaceAlias'. Existing addresses were not changed."
    } else { Write-Host "No provisioning backup found at $BackupPath." }
    exit 0
}

$folder = Split-Path -Parent $BackupPath
if ($folder -and -not (Test-Path $folder)) { New-Item -ItemType Directory -Path $folder -Force | Out-Null }
if (Get-NetIPAddress -InterfaceIndex $ifIndex -IPAddress $PcProvisionIp -ErrorAction SilentlyContinue) {
    Write-Host "Provisioning address $PcProvisionIp already exists."
} else {
    New-NetIPAddress -InterfaceIndex $ifIndex -IPAddress $PcProvisionIp -PrefixLength $PrefixLength -SkipAsSource $true | Out-Null
}
$dest = "$RobotWiredIp/32"
if (-not (Get-NetRoute -InterfaceIndex $ifIndex -DestinationPrefix $dest -ErrorAction SilentlyContinue)) {
    New-NetRoute -InterfaceIndex $ifIndex -DestinationPrefix $dest -NextHop "0.0.0.0" -RouteMetric 3 -PolicyStore ActiveStore | Out-Null
}
[pscustomobject]@{ AddedAddress = $PcProvisionIp; DestinationPrefix = $dest; NextHop = "0.0.0.0"; InterfaceIndex = $ifIndex; CreatedAt = (Get-Date).ToString('o') } |
    ConvertTo-Json | Set-Content -Encoding UTF8 $BackupPath
Write-Host "Temporary provisioning path is active: $PcProvisionIp/$PrefixLength -> $RobotWiredIp via '$InterfaceAlias'."
Write-Host "Run discover_second_ginger_ip.ps1 -InterfaceAlias '$InterfaceAlias' to probe services."
Write-Host "This is not a DHCP server; it is the static fallback required when the RJ45 peer supplies no lease."
