#!/usr/bin/env bash
set -euo pipefail

# Run on the second Ginger after temporary RJ45 discovery. No Wi-Fi password is stored here.
CONNECTION="${GINGER2_WIFI_CONNECTION:-Turinglnno}"
INTERFACE="${GINGER2_WIFI_INTERFACE:-wlan0}"
MODE="${GINGER2_WIFI_MODE:-dhcp}" # dhcp or static
GINGER_IP="${GINGER2_WIFI_IP:-192.168.1.241}"
PREFIX="${WIFI_PREFIX:-23}"
GATEWAY="${WIFI_GATEWAY:-192.168.1.1}"
DGX_IP="${DGX_WIFI_IP:-192.168.1.217}"
WIRED_CONNECTION="${GINGER2_WIRED_CONNECTION:-ginger2-rj45}"
WIRED_INTERFACE="${GINGER2_WIRED_INTERFACE:-eth0}"
WIRED_MODE="${GINGER2_WIRED_MODE:-static}" # static or dhcp
WIRED_IP="${GINGER2_WIRED_IP:-192.168.88.2}"
WIRED_PREFIX="${WIRED_PREFIX:-24}"
PC_WIRED_IP="${PC_WIRED_IP:-192.168.88.1}"

command -v nmcli >/dev/null || { echo "nmcli is required" >&2; exit 2; }
if ! nmcli -t -f NAME connection show | grep -Fxq "$WIRED_CONNECTION"; then
  sudo nmcli connection add type ethernet ifname "$WIRED_INTERFACE" con-name "$WIRED_CONNECTION"
fi
if [[ "$WIRED_MODE" == "static" ]]; then
  if ping -c 1 -W 1 "$WIRED_IP" >/dev/null 2>&1; then
    echo "Refusing wired address $WIRED_IP: another host responds" >&2
    exit 3
  fi
  sudo nmcli connection modify "$WIRED_CONNECTION" ipv4.method manual ipv4.addresses "$WIRED_IP/$WIRED_PREFIX" ipv4.never-default yes ipv6.method disabled connection.autoconnect yes connection.autoconnect-priority 200
else
  sudo nmcli connection modify "$WIRED_CONNECTION" ipv4.method auto ipv4.never-default yes connection.autoconnect yes connection.autoconnect-priority 200
fi
sudo nmcli connection up "$WIRED_CONNECTION"
echo "Wired IPv4: $(ip -4 -o addr show dev "$WIRED_INTERFACE" | awk '{print $4}')"
ping -I "$WIRED_INTERFACE" -c 3 -W 2 "$PC_WIRED_IP"
if [[ "$MODE" == "static" ]]; then
  if ping -c 1 -W 1 "$GINGER_IP" >/dev/null 2>&1; then
    echo "Refusing static address $GINGER_IP: another host responds" >&2
    exit 3
  fi
  sudo nmcli connection modify "$CONNECTION" ipv4.method manual ipv4.addresses "$GINGER_IP/$PREFIX" ipv4.gateway "$GATEWAY" ipv4.dns "$GATEWAY" ipv4.routes "$DGX_IP/32" connection.autoconnect yes connection.autoconnect-priority 100
else
  sudo nmcli connection modify "$CONNECTION" ipv4.method auto connection.autoconnect yes connection.autoconnect-priority 100
fi
sudo nmcli connection up "$CONNECTION"
sudo iw dev "$INTERFACE" set power_save off 2>/dev/null || true
echo "Wi-Fi connection: $(nmcli -t -f NAME,DEVICE,STATE connection show --active | grep -F ":$INTERFACE:" || true)"
echo "IPv4: $(ip -4 -o addr show dev "$INTERFACE" | awk '{print $4}')"
echo "Route to DGX: $(ip route get "$DGX_IP" | head -n 1)"
ping -I "$INTERFACE" -c 3 -W 2 "$DGX_IP"
echo "Both wired and Wi-Fi paths passed from the robot side. Confirm the lease/reservation, then run verify_second_ginger_dual_links.ps1 before registering robot_02."
