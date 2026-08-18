#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_NAME="${GINGER_ROBOT_USER:-ginger}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run with sudo: sudo $0" >&2
  exit 2
fi

install -m 0644 "$ROOT/99-ginger-rplidar.rules" /etc/udev/rules.d/99-ginger-rplidar.rules
if id "$USER_NAME" >/dev/null 2>&1; then
  usermod -aG dialout "$USER_NAME"
fi
udevadm control --reload-rules
udevadm trigger --subsystem-match=tty

echo "Installed RPLIDAR udev rules. Replug the USB cable, then start a new login session."
echo "Expected stable device: /dev/ginger_rplidar"
ls -l /dev/ginger_rplidar /dev/serial/by-id/* /dev/ttyUSB* /dev/ttyACM* 2>/dev/null || true
