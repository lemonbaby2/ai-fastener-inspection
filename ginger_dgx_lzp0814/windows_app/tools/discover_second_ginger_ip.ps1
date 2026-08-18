param(
    [string]$InterfaceAlias = "",
    [string[]]$CandidateIps = @(
        "192.168.1.200", "192.168.1.201", "192.168.1.202", "192.168.1.240", "192.168.1.241",
        "192.168.88.2", "192.168.88.10", "192.168.88.100"
    ),
    [int[]]$Ports = @(22, 8765, 8766, 8767),
    [int]$TimeoutMs = 350,
    [string]$JsonOut = ""
)

$ErrorActionPreference = "Continue"

function Test-TcpPort {
    param([string]$HostName, [int]$PortNumber, [int]$WaitMs, [string]$LocalIp)
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        if ($LocalIp) {
            $localAddress = [System.Net.IPAddress]::Parse($LocalIp)
            $client.Client.Bind([System.Net.IPEndPoint]::new($localAddress, 0))
        }
        $task = $client.ConnectAsync($HostName, $PortNumber)
        if (-not $task.Wait($WaitMs)) { return $false }
        return $client.Connected
    } catch { return $false } finally { $client.Dispose() }
}

$adapter = $null
if ($InterfaceAlias) { $adapter = Get-NetAdapter -Name $InterfaceAlias -ErrorAction SilentlyContinue }
if (-not $adapter) {
    $adapter = Get-NetAdapter -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq 'Up' -and $_.InterfaceDescription -match 'Realtek.*(GbE|Ethernet)' } |
        Select-Object -First 1
}
if (-not $adapter) {
    Write-Error "An active physical Realtek RJ45 adapter was not found. Pass -InterfaceAlias explicitly."
    exit 2
}
$InterfaceAlias = $adapter.Name

$ipInfo = Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Select-Object IPAddress, PrefixLength, AddressState
$sourceIp = ($ipInfo | Where-Object { $_.AddressState -eq 'Preferred' } | Select-Object -First 1).IPAddress
$neighbors = Get-NetNeighbor -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notmatch '^(0|224|239|255)\.' } |
    Select-Object IPAddress, LinkLayerAddress, State

$observed = @($CandidateIps + ($neighbors | ForEach-Object { $_.IPAddress })) |
    Where-Object { $_ -and $_ -match '^\d{1,3}(\.\d{1,3}){3}$' } |
    Sort-Object -Unique
$rows = foreach ($ip in $observed) {
    $portState = [ordered]@{}
    foreach ($port in $Ports) { $portState["$port"] = Test-TcpPort -HostName $ip -PortNumber $port -WaitMs $TimeoutMs -LocalIp $sourceIp }
    $ping = $false
    try {
        $pingOutput = if ($sourceIp) { ping.exe -S $sourceIp -n 1 -w $TimeoutMs $ip 2>$null } else { ping.exe -n 1 -w $TimeoutMs $ip 2>$null }
        $ping = [bool](@($pingOutput | Select-String -Pattern 'TTL='))
    } catch {}
    [pscustomobject]@{
        Interface = $InterfaceAlias
        Candidate = $ip
        Ping = $ping
        Port22 = [bool]$portState['22']
        Port8765 = [bool]$portState['8765']
        Port8766 = [bool]$portState['8766']
        Port8767 = [bool]$portState['8767']
        LikelyGinger = ($ping -or $portState.Values -contains $true)
    }
}

[pscustomobject]@{
    CollectedAt = (Get-Date).ToString('o')
    Adapter = [pscustomobject]@{ Name = $adapter.Name; IfIndex = $adapter.ifIndex; Status = $adapter.Status; LinkSpeed = $adapter.LinkSpeed; IPv4 = @($ipInfo) }
    Neighbors = @($neighbors)
    Results = @($rows)
    Interpretation = "APIPA on the PC means no DHCP lease was observed. A positive port result identifies a reachable service, not proof that it is the new robot; confirm chassis serial/MAC before registration."
}

if ($JsonOut) {
    $parent = Split-Path -Parent $JsonOut
    if ($parent -and -not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    $obj = [pscustomobject]@{ CollectedAt = (Get-Date).ToString('o'); Adapter = $adapter.Name; IfIndex = $adapter.ifIndex; IPv4 = @($ipInfo); Neighbors = @($neighbors); Results = @($rows) }
    $obj | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 $JsonOut
}

Write-Host "=== Adapter ==="
$adapter | Select-Object Name, ifIndex, Status, LinkSpeed | Format-List
Write-Host "=== IPv4 ==="
$ipInfo | Format-Table -AutoSize
Write-Host "=== Candidate results ==="
$rows | Format-Table -AutoSize
