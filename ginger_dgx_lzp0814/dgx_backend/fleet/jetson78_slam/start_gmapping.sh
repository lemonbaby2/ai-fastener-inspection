#!/usr/bin/env bash
set -euo pipefail

source /opt/ros/noetic/setup.bash
: "${ROS_MASTER_URI:=http://192.168.1.200:11311}"
: "${ROS_IP:=192.168.1.88}"
: "${SCAN_TOPIC:=/scan}"
: "${BASE_FRAME:=base_footprint}"
: "${ODOM_FRAME:=odom}"
: "${MAP_FRAME:=map}"
export ROS_MASTER_URI ROS_IP

until rostopic info "${SCAN_TOPIC}" >/dev/null 2>&1; do
  echo "Waiting for ${SCAN_TOPIC} on ${ROS_MASTER_URI}"
  sleep 2
done

exec rosrun gmapping slam_gmapping \
  scan:="${SCAN_TOPIC}" \
  map:=/codex_slam/map \
  _base_frame:="${BASE_FRAME}" \
  _odom_frame:="${ODOM_FRAME}" \
  _map_frame:="${MAP_FRAME}" \
  _map_update_interval:=1.0 \
  _delta:=0.05 \
  _particles:=30 \
  _maxUrange:=8.0 \
  _minimumScore:=50.0
