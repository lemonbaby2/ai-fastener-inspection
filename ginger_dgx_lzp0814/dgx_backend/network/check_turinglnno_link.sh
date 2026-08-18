#!/usr/bin/env bash
set -euo pipefail

ROLE="${1:-dgx}"
if [[ "$ROLE" == "ginger" ]]; then
  peer="192.168.1.217"
  interface="wlan0"
  ports=(22 8877 7861)
else
  peer="192.168.1.240"
  interface="wlP9s9"
  ports=(22 8765 8766 8767)
fi

echo "route: $(ip route get "$peer" | head -n 1)"
ping -I "$interface" -c 5 -W 2 "$peer"
for port in "${ports[@]}"; do
  if timeout 3 bash -c "</dev/tcp/$peer/$port" 2>/dev/null; then
    echo "$peer:$port open"
  else
    echo "$peer:$port closed"
  fi
done
