#!/usr/bin/env bash
set -euo pipefail

SOURCE=${1:-}
DEVICE_ID=${DEVICE_ID:-ginger01}
DGX_HOST=${DGX_HOST:-192.168.1.217}
DGX_USER=${DGX_USER:-nvidia}
DGX_ROOT=${DGX_ROSBAG_ROOT:-/home/nvidia/slam_bags}
DATE_DIR=$(date +%Y%m%d)

[[ -n "${SOURCE}" && -e "${SOURCE}" ]] || {
  echo "Usage: $0 <bag-file-or-directory>" >&2
  exit 2
}
[[ "${DEVICE_ID}" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Invalid DEVICE_ID" >&2; exit 2; }
command -v rsync >/dev/null 2>&1 || { echo "rsync is required." >&2; exit 2; }
command -v ssh >/dev/null 2>&1 || { echo "ssh is required." >&2; exit 2; }

DEST="${DGX_ROOT}/${DEVICE_ID}/${DATE_DIR}"
echo "Checking DGX destination ${DGX_USER}@${DGX_HOST}:${DEST}"
ssh -o ConnectTimeout=8 "${DGX_USER}@${DGX_HOST}" "mkdir -p '${DEST}'"
rsync -a --partial --info=progress2 "${SOURCE}" "${DGX_USER}@${DGX_HOST}:${DEST}/"

BASE=$(basename "${SOURCE}")
ssh "${DGX_USER}@${DGX_HOST}" \
  "cd '${DEST}' && if [ -d '${BASE}' ]; then find '${BASE}' -type f -print0 | sort -z | xargs -0 sha256sum; else sha256sum '${BASE}'; fi" \
  > "${SOURCE%/}.dgx.sha256"
echo "DGX backup complete. Remote checksum saved to ${SOURCE%/}.dgx.sha256"
