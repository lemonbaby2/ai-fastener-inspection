# run_mock_demo.ps1 - 六设备 mock 联调演示
#
# 用法（管理员不需要）：
#   powershell -ExecutionPolicy Bypass -File tools\run_mock_demo.ps1
#
# 效果：启动 6 个 mock Jetson（127.0.0.1:18901..18906，3 台 Ginger + 3 台 patrol），
# App 以“直连六台 Jetson”模式启动，可查看设备列表、切换设备、一键解锁与全局急停。

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $root 'build-msvc-qt-v9-release\DGX_Platform_Console.exe'
$mock = Join-Path $root 'tools\mock_three_jetsons.py'
$qtBin = 'D:\Qt\6.8.0\msvc2022_64\bin'

if (Test-Path $qtBin) {
    $env:PATH = "$qtBin;$env:PATH"
}

if (-not (Test-Path $exe)) {
    Write-Host "[错误] 未找到 $exe" -ForegroundColor Red
    Write-Host "请先运行 tools\build_windows_msvc_qt.bat 完成编译"
    exit 1
}
if (-not (Test-Path $mock)) {
    Write-Host "[错误] 未找到 $mock" -ForegroundColor Red
    exit 1
}

$server = Start-Process python -ArgumentList $mock -WorkingDirectory $root -WindowStyle Hidden -PassThru
Start-Sleep -Seconds 2

$env:GINGER_DGX_ENDPOINTS = '[{"deviceId":"robot_01","name":"ginger-01","baseUrl":"http://127.0.0.1:18901","enabled":true},{"deviceId":"robot_02","name":"ginger-02","baseUrl":"http://127.0.0.1:18902","enabled":true},{"deviceId":"robot_03","name":"ginger-03","baseUrl":"http://127.0.0.1:18903","enabled":true},{"deviceId":"patrol_01","name":"patrol-01","baseUrl":"http://127.0.0.1:18904","enabled":true},{"deviceId":"patrol_02","name":"patrol-02","baseUrl":"http://127.0.0.1:18905","enabled":true},{"deviceId":"patrol_03","name":"patrol-03","baseUrl":"http://127.0.0.1:18906","enabled":true}]'

Write-Host "已启动 6 个 mock Jetson：robot_01/02/03 + patrol_01/02/03 (127.0.0.1:18901..18906)" -ForegroundColor Green
Write-Host "正在启动 App（关闭 App 后自动停止 mock）..." -ForegroundColor Green

& $exe

if (-not $server.HasExited) {
    Stop-Process -Id $server.Id -Force
}
Write-Host "演示结束。"
