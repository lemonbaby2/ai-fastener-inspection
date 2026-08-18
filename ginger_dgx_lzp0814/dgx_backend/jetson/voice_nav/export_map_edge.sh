#!/usr/bin/env bash
set -euo pipefail
NAME=${1:-ginger01_map_$(date +%Y%m%d_%H%M%S)}
OUT=${MAP_DIR:-${HOME}/ginger-edge-data/maps}
mkdir -p "${OUT}"
if command -v ros2 >/dev/null 2>&1 && command -v nav2_map_server >/dev/null 2>&1; then
  source /opt/ros/${ROS_DISTRO:-humble}/setup.bash
  ros2 run nav2_map_server map_saver_cli -f "${OUT}/${NAME}" --ros-args -p save_map_timeout:=5.0
elif command -v rosrun >/dev/null 2>&1 && command -v map_saver >/dev/null 2>&1; then
  source /opt/ros/${ROS_DISTRO:-noetic}/setup.bash
  rosrun map_server map_saver -f "${OUT}/${NAME}"
else
  echo "Map saver for the active ROS distribution is unavailable." >&2; exit 2
fi
echo "Map exported under ${OUT}/${NAME}.pgm and .yaml"
