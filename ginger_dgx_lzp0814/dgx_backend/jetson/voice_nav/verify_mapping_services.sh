#!/usr/bin/env bash
set -euo pipefail
OUT=${1:-jetson_mapping_service_report_$(date +%Y%m%d_%H%M%S).txt}
{
  echo "# Ginger01 mapping service report $(date -Is)"; hostname; uname -a
  echo "## memory"; free -h; df -h "${HOME}"
  echo "## GPU"; tegrastats --interval 1000 --count 3 2>/dev/null || true
  if command -v ros2 >/dev/null 2>&1; then
    source /opt/ros/${ROS_DISTRO:-humble}/setup.bash
    echo "## ROS2 nodes"; ros2 node list 2>/dev/null | grep -E 'rplidar|slam|controller|camera' || true
    echo "## ROS2 scan frequency"; ros2 topic hz /scan --window 5 2>/dev/null | head -5 || true
    echo "## ROS2 map topics"; ros2 topic list 2>/dev/null | grep -E '^/(map|scan|odom|tf)' || true
  elif command -v rostopic >/dev/null 2>&1; then
    source /opt/ros/${ROS_DISTRO:-noetic}/setup.bash
    echo "## ROS1 nodes"; rosnode list | grep -E 'rplidar|gmapping|slam|controller|camera' || true
    echo "## ROS1 scan frequency"; timeout 8 rostopic hz /scan 2>/dev/null || true
  else echo "ROS CLI missing"; fi
  echo "## RViz"; command -v rviz2 >/dev/null && echo rviz2=available || true; command -v rviz >/dev/null && echo rviz=available || true
} | tee "${OUT}"
echo "Report written to ${OUT}"
