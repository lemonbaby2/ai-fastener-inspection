#!/usr/bin/env bash
set -euo pipefail

ROOT="${FLEET_STORAGE_ROOT:-/data/fleet}"
OWNER="${FLEET_OWNER:-nvidia:nvidia}"

if [[ $# -eq 0 ]]; then
  ROBOTS=(robot_01 robot_02 robot_03 robot_04 robot_05 robot_06)
else
  ROBOTS=("$@")
fi

install -d -m 0750 -o "${OWNER%%:*}" -g "${OWNER##*:}" "$ROOT" "$ROOT/shared-models"
for robot in "${ROBOTS[@]}"; do
  if [[ ! "$robot" =~ ^robot_0[1-6]$ ]]; then
    echo "invalid robot id: $robot" >&2
    exit 2
  fi
  for directory in rosbags maps media datasets reconstructions logs cache config models reports; do
    install -d -m 0750 -o "${OWNER%%:*}" -g "${OWNER##*:}" "$ROOT/$robot/$directory"
  done
  printf '%s\n' "$robot provisioned at $ROOT/$robot"
done
