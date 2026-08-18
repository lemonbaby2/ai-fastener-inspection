#!/usr/bin/env bash
set -euo pipefail
OUT=${1:-jetson_lidar_ros_report_$(date +%Y%m%d_%H%M%S).txt}
{
  echo "# 2D LiDAR/ROS report $(date -Is)"; hostname; ip -br addr
  if command -v ros2 >/dev/null; then
    echo '## ros2 topics'; ros2 topic list 2>/dev/null | grep -E 'scan|odom|tf|map' || true
    for t in /scan /scan_filtered /lidar/scan; do
      echo "## ${t}"; ros2 topic echo --once --qos-durability volatile "${t}" 2>/dev/null | head -40 || true
    done
  elif command -v rostopic >/dev/null; then
    echo '## ros1 topics'; rostopic list | grep -E 'scan|odom|tf|map' || true
  else echo 'ROS CLI unavailable; install/use the JetPack-matched ROS environment.'; fi
  command -v rviz2 >/dev/null && echo 'rviz2=available' || echo 'rviz2=missing'
} | tee "${OUT}"
echo "Report written to ${OUT}"
