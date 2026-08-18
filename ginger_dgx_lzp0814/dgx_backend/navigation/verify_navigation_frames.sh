#!/usr/bin/env bash
set -euo pipefail

source /opt/ros/melodic/setup.bash
source /vendor/ginger_robot/install/setup.bash

global_frame="$(rosparam get /move_base/global_costmap/global_frame)"
teb_frame="$(rosparam get /move_base/TebLocalPlannerROS/map_frame)"
map_frame="$(rostopic echo -n 1 /codex_slam/map/header/frame_id | tr -d '[:space:]')"

printf 'global_costmap=%s teb=%s slam=%s\n' "$global_frame" "$teb_frame" "$map_frame"
if [[ "$global_frame" != "$map_frame" || "$teb_frame" != "$map_frame" ]]; then
  echo "FAIL: navigation and SLAM frames are not aligned" >&2
  exit 2
fi
timeout 5 rosrun tf tf_echo "$map_frame" base_footprint >/dev/null
rostopic echo -n 1 /scan/header/stamp >/dev/null
echo "PASS: frame alignment and live scan are available"
