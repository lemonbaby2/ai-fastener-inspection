param([string]$StateRoot = "$env:ProgramData\GingerDGX\robot_02")
$pidFile = Join-Path $StateRoot "reverse-tunnel.pid"
if (-not (Test-Path $pidFile)) { Write-Host "No robot_02 tunnel PID file."; exit 0 }
$pidValue = [int](Get-Content -Raw $pidFile)
$process = Get-Process -Id $pidValue -ErrorAction SilentlyContinue
if ($process -and $process.ProcessName -eq "ssh") { Stop-Process -Id $pidValue; Write-Host "Stopped robot_02 tunnel PID $pidValue." }
Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
