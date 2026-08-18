#!/usr/bin/env bash
set -euo pipefail

DEVICE_ID=${DEVICE_ID:-ginger01}
DURATION_SEC=${1:-300}
EDGE_DATA_ROOT=${EDGE_DATA_ROOT:-"${HOME}/ginger-edge-data"}
STAMP=$(date +%Y%m%d_%H%M%S)
OUT_ROOT="${EDGE_DATA_ROOT}/rosbags/${DEVICE_ID}/$(date +%Y%m%d)"
BAG_NAME="${DEVICE_ID}_slam_${STAMP}"
TOPICS=(/scan /odom /tf /tf_static /map /cmd_vel)

[[ "${DEVICE_ID}" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Invalid DEVICE_ID" >&2; exit 2; }
[[ "${DURATION_SEC}" =~ ^[0-9]+$ ]] && (( DURATION_SEC >= 10 )) || {
  echo "Duration must be an integer of at least 10 seconds." >&2
  exit 2
}
mkdir -p "${OUT_ROOT}"

topic_present() {
  local topic=$1
  printf '%s\n' "${AVAILABLE_TOPICS}" | grep -Fxq "${topic}"
}

if command -v ros2 >/dev/null 2>&1; then
  source "/opt/ros/${ROS_DISTRO:-humble}/setup.bash"
  AVAILABLE_TOPICS=$(ros2 topic list 2>/dev/null || true)
  for required in /scan /odom /tf; do
    topic_present "${required}" || { echo "Required live topic missing: ${required}" >&2; exit 3; }
  done
  echo "Recording ROS2 SLAM topics for ${DURATION_SEC}s to ${OUT_ROOT}/${BAG_NAME}"
  timeout --signal=INT --kill-after=10 "${DURATION_SEC}" \
    ros2 bag record -o "${OUT_ROOT}/${BAG_NAME}" "${TOPICS[@]}" || status=$?
  status=${status:-0}
  (( status == 0 || status == 124 || status == 130 )) || exit "${status}"
  BAG_PATH="${OUT_ROOT}/${BAG_NAME}"
  ros2 bag info "${BAG_PATH}" > "${BAG_PATH}/bag_info.txt"
elif command -v rosbag >/dev/null 2>&1; then
  source "/opt/ros/${ROS_DISTRO:-noetic}/setup.bash"
  AVAILABLE_TOPICS=$(rostopic list 2>/dev/null || true)
  for required in /scan /odom /tf; do
    topic_present "${required}" || { echo "Required live topic missing: ${required}" >&2; exit 3; }
  done
  BAG_PATH="${OUT_ROOT}/${BAG_NAME}.bag"
  echo "Recording ROS1 SLAM topics for ${DURATION_SEC}s to ${BAG_PATH}"
  timeout --signal=INT --kill-after=10 "${DURATION_SEC}" \
    rosbag record -O "${BAG_PATH}" "${TOPICS[@]}" || status=$?
  status=${status:-0}
  (( status == 0 || status == 124 || status == 130 )) || exit "${status}"
  rosbag info "${BAG_PATH}" > "${BAG_PATH}.info.txt"
else
  echo "Neither ROS2 nor ROS1 bag tooling is available." >&2
  exit 2
fi

MANIFEST="${OUT_ROOT}/${BAG_NAME}.sha256"
if [[ -d "${BAG_PATH}" ]]; then
  find "${BAG_PATH}" -type f -print0 | sort -z | xargs -0 sha256sum > "${MANIFEST}"
else
  sha256sum "${BAG_PATH}" > "${MANIFEST}"
fi
echo "Bag complete: ${BAG_PATH}"
echo "Checksum manifest: ${MANIFEST}"
