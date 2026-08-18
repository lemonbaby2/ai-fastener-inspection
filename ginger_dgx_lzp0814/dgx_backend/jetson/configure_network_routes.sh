#!/usr/bin/env bash
set -euo pipefail

DGX_IP=${DGX_IP:-192.168.1.217}
WIFI_DEVICE=${WIFI_DEVICE:-$(ip -4 -o addr show | awk '$2 ~ /^wl/ {print $2; exit}')}

[[ -n "${WIFI_DEVICE}" ]] || { echo "No active Wi-Fi device found"; exit 2; }
WIFI_CONNECTION=$(nmcli -t -f NAME,DEVICE connection show --active | awk -F: -v dev="${WIFI_DEVICE}" '$2 == dev {print $1; exit}')
[[ -n "${WIFI_CONNECTION}" ]] || { echo "No NetworkManager connection found for ${WIFI_DEVICE}"; exit 2; }

echo "Before: $(ip route get "${DGX_IP}" | head -n1)"
if ip route get "${DGX_IP}" | head -n1 | grep -q "dev ${WIFI_DEVICE}"; then
  echo "DGX route already uses Wi-Fi"
  exit 0
fi

echo "Adding persistent host route ${DGX_IP}/32 to ${WIFI_CONNECTION} (${WIFI_DEVICE})"
sudo nmcli connection modify "${WIFI_CONNECTION}" +ipv4.routes "${DGX_IP}/32"
sudo nmcli device reapply "${WIFI_DEVICE}"
echo "After: $(ip route get "${DGX_IP}" | head -n1)"
curl -fsS --max-time 5 "http://${DGX_IP}:8877/api/health" >/dev/null
echo "DGX dashboard reachable over Wi-Fi"
