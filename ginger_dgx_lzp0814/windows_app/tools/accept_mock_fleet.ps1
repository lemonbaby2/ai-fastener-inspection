# accept_mock_fleet.ps1 - 六设备 mock 联调自动验收
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File tools\accept_mock_fleet.ps1
#
# 覆盖：六端点 health / fleet 单设备与身份字段 / snapshot 身份与桥接结构 /
#       运行时授权（arm/disarm）/ 相机 / 全局急停 / 动作路由（X-Ginger-Robot-Id）。
#       全部 PASS 即后端直连链路合格。

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$mock = Join-Path $root 'tools\mock_three_jetsons.py'
$script:failedCount = 0

function Check {
    param([string]$Name, [bool]$Ok)
    if ($Ok) {
        Write-Host "[PASS] $Name" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] $Name" -ForegroundColor Red
        $script:failedCount++
    }
}

$server = Start-Process python -ArgumentList $mock -WorkingDirectory $root -WindowStyle Hidden -PassThru
Start-Sleep -Seconds 2

$ports = @(18901, 18902, 18903, 18904, 18905, 18906)
$robots = @('robot_01', 'robot_02', 'robot_03', 'patrol_01', 'patrol_02', 'patrol_03')
for ($i = 0; $i -lt $ports.Count; $i++) {
    $port = $ports[$i]
    $rid = $robots[$i]

    $health = curl.exe -sS "http://127.0.0.1:$port/api/health" | ConvertFrom-Json
    Check "health $rid ($port)" ($health.ok -eq $true)

    $fleet = curl.exe -sS "http://127.0.0.1:$port/api/fleet" | ConvertFrom-Json
    Check "fleet $rid 单设备" ($fleet.items.Count -eq 1 -and $fleet.items[0].robot_id -eq $rid)
    Check "fleet $rid 身份匹配" ($fleet.items[0].identity_match -eq $true -and $fleet.items[0].reported_robot_id -eq $rid)

    $snapshot = curl.exe -sS "http://127.0.0.1:$port/api/fleet/$rid/snapshot" | ConvertFrom-Json
    Check "snapshot $rid 身份" ($snapshot.identity_match -eq $true -and $snapshot.reported_robot_id -eq $rid)

    $directSnapshot = curl.exe -sS "http://127.0.0.1:$port/api/snapshot" | ConvertFrom-Json
    Check "snapshot 直连 $rid" ($directSnapshot.ok -eq $true -and $directSnapshot.identity_match -eq $true)

    $bridgeSchema = $directSnapshot.data.bridge.ok -eq $true -and -not $directSnapshot.data.bridge.stale
    Check "snapshot 桥接结构 $rid" ($bridgeSchema)

    $cameraStatus = curl.exe -s -o NUL -w "%{http_code}" "http://127.0.0.1:$port/api/fleet/$rid/camera/front.jpg"
    Check "相机 $rid" ($cameraStatus -eq '200')

    $estop = curl.exe -sS -X POST "http://127.0.0.1:$port/api/safety/estop" | ConvertFrom-Json
    Check "急停 $rid" ($estop.ok -eq $true -and $estop.estop -eq $true)

    $arm = curl.exe -sS -X POST -H "Content-Type: application/json" -d '{"ttl_s":120}' "http://127.0.0.1:$port/api/runtime/arm" | ConvertFrom-Json
    $disarm = curl.exe -sS -X POST -H "Content-Type: application/json" -d '{"reason":"acceptance"}' "http://127.0.0.1:$port/api/runtime/disarm" | ConvertFrom-Json
    Check "运行时授权 $rid" ($arm.ok -eq $true -and $arm.armed -eq $true -and $disarm.ok -eq $true)
}

$action = curl.exe -sS -X POST -H "X-Ginger-Robot-Id: robot_02" -H "Content-Type: application/json" -d '{"linear_x":0.05}' "http://127.0.0.1:18902/robot-api/manual/pulse" | ConvertFrom-Json
Check "动作路由 robot_02" ($action.ok -eq $true -and $action.robot_id -eq 'robot_02')

if (-not $server.HasExited) {
    Stop-Process -Id $server.Id -Force
}

Write-Host ""
if ($script:failedCount -eq 0) {
    Write-Host "验收结果：全部 PASS（$($ports.Count * 9 + 1) 项）" -ForegroundColor Green
} else {
    Write-Host "验收结果：$script:failedCount 项 FAIL" -ForegroundColor Red
    exit 1
}
