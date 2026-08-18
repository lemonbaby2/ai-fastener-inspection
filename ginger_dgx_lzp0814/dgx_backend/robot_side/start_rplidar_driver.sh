#!/usr/bin/env bash
set -euo pipefail

if [[ -f /opt/ros/melodic/setup.bash ]]; then
  source /opt/ros/melodic/setup.bash
fi
if [[ -f /vendor/ginger_robot/install/setup.bash ]]; then
  source /vendor/ginger_robot/install/setup.bash
fi

DEVICE="${GINGER_RPLIDAR_DEVICE:-/dev/ginger_rplidar}"
FRAME="${GINGER_RPLIDAR_FRAME:-laser}"
PACKAGE="${GINGER_RPLIDAR_PACKAGE:-rplidar_ros}"
LAUNCH="${GINGER_RPLIDAR_LAUNCH:-rplidar.launch}"

if [[ ! -e "$DEVICE" ]]; then
  echo "RPLIDAR device missing: $DEVICE" >&2
  exit 3
fi
if [[ ! -r "$DEVICE" || ! -w "$DEVICE" ]]; then
  echo "RPLIDAR permission denied: $DEVICE; install udev rules and add ginger to dialout" >&2
  exit 4
fi
if ! command -v roslaunch >/dev/null 2>&1; then
  echo "roslaunch unavailable; verify ROS Melodic and Ginger workspace setup" >&2
  exit 5
fi

exec roslaunch "$PACKAGE" "$LAUNCH" serial_port:="$DEVICE" frame_id:="$FRAME"
