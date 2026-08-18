#!/usr/bin/env bash
set -euo pipefail

CONNECTION="${GINGER_WIFI_CONNECTION:-Turinglnno}"
INTERFACE="${GINGER_WIFI_INTERFACE:-wlan0}"
GINGER_IP="${GINGER_WIFI_IP:-192.168.1.240}"
DGX_IP="${DGX_WIFI_DGX_IP:-192.168.1.217}"

sudo nmcli connection modify "$CONNECTION" \
  ipv4.method manual \
  ipv4.addresses "$GINGER_IP/23" \
  ipv4.gateway 192.168.1.1 \
  ipv4.routes "$DGX_IP/32" \
  ipv4.route-metric 50 \
  802-11-wireless.powersave 2 \
  connection.autoconnect yes \
  connection.autoconnect-priority 100

sudo ip route replace "$DGX_IP/32" dev "$INTERFACE" src "$GINGER_IP" metric 5
sudo iwconfig "$INTERFACE" power off || true

tmp_file="$(mktemp)"
grep -v 'ginger-dgx-managed' /etc/hosts > "$tmp_file"
echo "$DGX_IP dgx-spark spark-a8d2 dgx-spark.local spark-a8d2.local # ginger-dgx-managed" >> "$tmp_file"
sudo install -m 644 "$tmp_file" /etc/hosts
rm -f "$tmp_file"

ip route get "$DGX_IP"
ping -I "$INTERFACE" -c 3 -W 2 "$DGX_IP"

