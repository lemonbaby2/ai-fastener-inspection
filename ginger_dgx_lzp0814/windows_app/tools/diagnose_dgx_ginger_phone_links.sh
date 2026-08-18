#!/usr/bin/env bash
set -u

DGX_IP="${DGX_IP:-192.168.1.217}"
GINGER_IP="${GINGER_IP:-192.168.1.240}"
PHONE_WIFI_IP="${PHONE_WIFI_IP:-192.168.0.108}"

echo "=== DGX Host ==="
hostname || true
date || true

echo
echo "=== DGX Interfaces ==="
ip -br addr || true

echo
echo "=== DGX Routes ==="
ip route || true

echo
echo "=== ICMP Ping ==="
for ip in "$DGX_IP" "$GINGER_IP" "$PHONE_WIFI_IP" 192.168.1.1; do
  echo "--- ping $ip"
  ping -c 2 -W 1 "$ip" || true
done

echo
echo "=== TCP Ports ==="
python3 - <<PY
import socket
checks = [
    ("ginger_state_bridge", "$GINGER_IP", 8767),
    ("ginger_original_web", "$GINGER_IP", 8765),
    ("ginger_ssh", "$GINGER_IP", 22),
    ("phone_http_8767", "$PHONE_WIFI_IP", 8767),
    ("phone_wireless_adb", "$PHONE_WIFI_IP", 5555),
    ("dgx_backend_local", "127.0.0.1", 8877),
    ("dgx_backend_lan", "$DGX_IP", 8877),
]
for name, host, port in checks:
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect((host, port))
        print(f"{name:24s} {host}:{port:<5d} OPEN")
    except Exception as exc:
        print(f"{name:24s} {host}:{port:<5d} CLOSED  {exc}")
    finally:
        s.close()
PY

echo
echo "=== HTTP Health ==="
for url in \
  "http://127.0.0.1:8877/" \
  "http://${DGX_IP}:8877/" \
  "http://${GINGER_IP}:8767/health" \
  "http://${GINGER_IP}:8765/" \
  "http://${PHONE_WIFI_IP}:8767/health"; do
  echo "--- $url"
  curl -sS -m 4 -i "$url" | head -c 600 || true
  echo
done

echo
echo "=== USB / ADB / Bluetooth ==="
if command -v adb >/dev/null 2>&1; then
  adb devices -l || true
else
  echo "adb_not_found: install with: sudo apt update && sudo apt install -y android-tools-adb"
fi

if command -v lsusb >/dev/null 2>&1; then
  lsusb || true
else
  echo "lsusb_not_found"
fi

if command -v bluetoothctl >/dev/null 2>&1; then
  bluetoothctl devices || true
else
  echo "bluetoothctl_not_found"
fi

echo
echo "=== Docker Containers ==="
if command -v docker >/dev/null 2>&1; then
  docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' || true
else
  echo "docker_not_found"
fi

echo
echo "=== Recommended Topology ==="
cat <<'TXT'
PC Windows App / Browser
  -> Wi-Fi TuringInno 192.168.0.151/23
  -> DGX Spark wlP9s9 192.168.1.217:8877
  -> DGX inference/training containers
  -> Ginger state/control bridge 192.168.1.240:8767 / 8765
  -> Robot motion only through safety orchestrator; no raw motion command from phone/web/LLM.

Phone current role:
  - Wi-Fi IP 192.168.0.108 is reachable.
  - Port 5555 open means wireless ADB path may be usable after authorization.
  - HTTP 8767 is currently closed on phone, so phone is not running a Ginger bridge service.
  - Bluetooth is visible, but use it only for low-rate fallback/status, not video, point cloud, or model data.
TXT
