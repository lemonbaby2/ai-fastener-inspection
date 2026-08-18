#!/usr/bin/env bash
set -euo pipefail

ROOT="${FLEET_STORAGE_ROOT:-/data/fleet}"
ROSBAG_DAYS="${ROSBAG_RETENTION_DAYS:-14}"
MEDIA_DAYS="${MEDIA_RETENTION_DAYS:-30}"
MIN_FREE_GB="${FLEET_MIN_FREE_GB:-250}"

free_gb="$(df -BG --output=avail "$ROOT" | tail -1 | tr -dc '0-9')"
if (( free_gb < MIN_FREE_GB )); then
  echo "refusing automatic deletion: only ${free_gb} GiB free; archive review required" >&2
  exit 3
fi

find "$ROOT" -type f -path '*/rosbags/*' -mtime "+$ROSBAG_DAYS" -print -delete
find "$ROOT" -type f -path '*/media/*' -mtime "+$MEDIA_DAYS" -print -delete
