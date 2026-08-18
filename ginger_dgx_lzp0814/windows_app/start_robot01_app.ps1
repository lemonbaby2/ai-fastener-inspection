$ErrorActionPreference = 'Stop'

$endpoint = 'http://192.168.1.217:8877'
$endpoints = '[{"deviceId":"robot_01","name":"ginger-01","baseUrl":"http://192.168.1.217:8877","enabled":true},{"deviceId":"robot_02","name":"ginger-02","baseUrl":"http://192.168.1.217:8877","enabled":true}]'

[Environment]::SetEnvironmentVariable('GINGER_DGX_ENDPOINT', $endpoint, 'User')
[Environment]::SetEnvironmentVariable('GINGER_DGX_ENDPOINTS', $endpoints, 'User')
[Environment]::SetEnvironmentVariable('GINGER_ACTIVE_ROBOT', 'robot_01', 'User')
[Environment]::SetEnvironmentVariable('GINGER_OPEN_LAB', '1', 'User')

$env:GINGER_DGX_ENDPOINT = $endpoint
$env:GINGER_DGX_ENDPOINTS = $endpoints
$env:GINGER_ACTIVE_ROBOT = 'robot_01'
$env:GINGER_OPEN_LAB = '1'

Get-Process -Name 'DGX_Platform_Console' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 700

$exe = Join-Path $PSScriptRoot 'build-msvc-qt-v9-release\DGX_Platform_Console.exe'
Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe)
