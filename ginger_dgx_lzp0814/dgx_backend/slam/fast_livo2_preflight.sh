#!/usr/bin/env bash
set -euo pipefail

ROS_MASTER_URI="${ROS_MASTER_URI:-http://127.0.0.1:11311}"
export ROS_MASTER_URI

topic_type() {
  timeout 4 rostopic type "$1" 2>/dev/null || true
}

find_topic() {
  local expected="$1"
  shift
  for topic in "$@"; do
    if [[ "$(topic_type "$topic")" == "$expected" ]]; then
      echo "$topic"
      return 0
    fi
  done
  return 1
}

lidar_topic="$(find_topic sensor_msgs/PointCloud2 /livox/lidar /velodyne_points /ouster/points /points_raw /lidar/points || true)"
imu_topic="$(find_topic sensor_msgs/Imu /livox/imu /imu/data /imu/data_raw /ginger/imu_chassis || true)"
camera_topic="$(find_topic sensor_msgs/Image /camera/rgb/image_raw /robot_vision/raw /ginger/head_camera/face/image || true)"
rtk_topic="$(find_topic sensor_msgs/NavSatFix /fix /gps/fix /rtk/fix /gnss/fix || true)"

echo "ROS_MASTER_URI=$ROS_MASTER_URI"
echo "3D_LIDAR=${lidar_topic:-MISSING}"
echo "IMU=${imu_topic:-MISSING}"
echo "CAMERA=${camera_topic:-MISSING}"
echo "RTK=${rtk_topic:-MISSING_OPTIONAL}"

if [[ -z "$lidar_topic" || -z "$imu_topic" ]]; then
  echo "BLOCKED: FAST-LIVO2 requires a calibrated 3D LiDAR PointCloud2 stream and IMU stream." >&2
  exit 2
fi

echo "READY: required FAST-LIVO2 inputs exist; verify timestamp sync and lidar-to-imu extrinsics before launch."

