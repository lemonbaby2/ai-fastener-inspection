#!/usr/bin/env bash
set -euo pipefail

CONNECTION="${DGX_WIFI_CONNECTION:-Turinglnno}"
INTERFACE="${DGX_WIFI_INTERFACE:-wlP9s9}"
DGX_IP="${DGX_WIFI_IP:-192.168.1.217}"
GINGER_IP="${GINGER_WIFI_IP:-192.168.1.240}"
PREFIX="${WIFI_PREFIX:-23}"
GATEWAY="${WIFI_GATEWAY:-192.168.1.1}"

sudo nmcli connection modify "$CONNECTION" \
  ipv4.method manual \
  ipv4.addresses "$DGX_IP/$PREFIX" \
  ipv4.gateway "$GATEWAY" \
  ipv4.dns "$GATEWAY" \
  ipv4.routes "$GINGER_IP/32" \
  ipv4.route-metric 600 \
  802-11-wireless.powersave 2 \
  connection.autoconnect yes

sudo ip route replace "$GINGER_IP/32" dev "$INTERFACE" src "$DGX_IP" metric 5
sudo iw dev "$INTERFACE" set power_save off || true

tmp_file="$(mktemp)"
grep -v 'ginger-dgx-managed' /etc/hosts > "$tmp_file"
echo "$GINGER_IP ginger cmros ginger.local cmros.local # ginger-dgx-managed" >> "$tmp_file"
sudo install -m 644 "$tmp_file" /etc/hosts
rm -f "$tmp_file"

ip route get "$GINGER_IP"
ping -I "$INTERFACE" -c 3 -W 2 "$GINGER_IP"
