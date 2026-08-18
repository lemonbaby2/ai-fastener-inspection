param(
    [string]$JetsonUsbIp = "192.168.55.1",
    [string]$DgxIp = "192.168.1.217"
)

$ErrorActionPreference = "Continue"
$targets = @(
    @{Name="Jetson SSH"; Host=$JetsonUsbIp; Port=22},
    @{Name="Jetson App API"; Host=$JetsonUsbIp; Port=8877},
    @{Name="DGX App API"; Host=$DgxIp; Port=8877}
)
foreach ($target in $targets) {
    $ok = Test-NetConnection $target.Host -Port $target.Port -InformationLevel Quiet
    [PSCustomObject]@{Name=$target.Name; Endpoint="$($target.Host):$($target.Port)"; Online=$ok}
}

foreach ($base in @("http://${JetsonUsbIp}:8877", "http://${DgxIp}:8877")) {
    try {
        $watch = [Diagnostics.Stopwatch]::StartNew()
        $result = Invoke-RestMethod -Uri "$base/api/health" -TimeoutSec 5
        $watch.Stop()
        [PSCustomObject]@{Endpoint=$base; Http200=$true; LatencyMs=$watch.ElapsedMilliseconds; BridgeOnline=$result.bridge_online}
    } catch {
        [PSCustomObject]@{Endpoint=$base; Http200=$false; LatencyMs=-1; BridgeOnline=$false; Error=$_.Exception.Message}
    }
}
