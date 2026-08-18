#!/usr/bin/env bash
set -euo pipefail

# Run on Jetson203 after an operator has completed SSH authentication.
# No password is accepted on the command line and no secret is written.
OUT=${1:-"$HOME/ginger-v12/jetson203-inventory-$(date +%Y%m%d_%H%M%S).txt"}
mkdir -p "$(dirname "$OUT")"
{
  echo "timestamp=$(date -Is)"
  echo "hostname=$(hostname)"
  echo "kernel=$(uname -a)"
  echo "arch=$(uname -m)"
  echo "--- memory ---"; free -h
  echo "--- disk ---"; df -h /
  echo "--- usb ---"; lsusb || true
  echo "--- capture devices ---"; arecord -l || true
  echo "--- playback devices ---"; aplay -l || true
  echo "--- gpu ---"; tegrastats --interval 1000 --count 3 2>&1 || true
  echo "--- ros topics ---"; (source /opt/ros/humble/setup.bash 2>/dev/null && ros2 topic list) || true
  echo "--- ros scan hz ---"; (source /opt/ros/humble/setup.bash 2>/dev/null && timeout 8 ros2 topic hz /scan --window 5) || true
  echo "--- local ports ---"; ss -ltnp || true
} | tee "$OUT"
echo "inventory_written=$OUT"
