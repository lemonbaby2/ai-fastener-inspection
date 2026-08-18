#!/usr/bin/env bash
set -u

# Read-only field acceptance check for the real Ginger ROS1 chain.
# It deliberately exits non-zero when a required signal is absent or stale.
OUT="${1:-/tmp/ginger-rplidar-validation-$(date +%Y%m%d-%H%M%S).log}"
exec > >(tee "$OUT") 2>&1

echo "Ginger RPLIDAR live validation $(date -Is)"
echo "host=$(hostname) user=$(id -un)"
fail=0
check_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "MISSING command: $1"; fail=1; }; }

# SSH shells commonly do not source ROS. Load the first installed setup file
# unless the operator supplied an explicit GINGER_ROS_SETUP path.
if [[ -z "${GINGER_ROS_SETUP:-}" ]]; then
  for candidate in /opt/ros/*/setup.bash /home/*/ros_ws/install/setup.bash /home/*/catkin_ws/devel/setup.bash; do
    if [[ -f "$candidate" ]]; then GINGER_ROS_SETUP="$candidate"; break; fi
  done
fi
if [[ -n "${GINGER_ROS_SETUP:-}" && -f "$GINGER_ROS_SETUP" ]]; then
  # shellcheck disable=SC1090
  source "$GINGER_ROS_SETUP"
  echo "ros_setup=$GINGER_ROS_SETUP"
else
  echo "ros_setup=not-found"
fi
echo "ROS_MASTER_URI=${ROS_MASTER_URI:-unset}"
for cmd in rostopic rosnode rosparam curl; do check_cmd "$cmd"; done

echo "-- serial devices --"
ls -l /dev/serial/by-id /dev/ttyUSB* /dev/ttyACM* 2>/dev/null || { echo "NO_SERIAL_DEVICE"; fail=1; }
echo "-- simulation clock --"
SIM_TIME="$(rosparam get /use_sim_time 2>/dev/null || echo unknown)"
echo "use_sim_time=$SIM_TIME"
[[ "$SIM_TIME" == "false" ]] || { echo "FAIL use_sim_time must be false for hardware acceptance"; fail=1; }
echo "-- relevant nodes/topics --"
timeout 8 rosnode list 2>/dev/null | egrep 'rplidar|scan|slam|cartographer|gmapping|hector' || true
timeout 8 rostopic list 2>/dev/null | egrep 'scan|rplidar|laser|map|tf' || true
echo "-- scan rate (5 seconds) --"
HZ="$(timeout 7 rostopic hz /scan 2>&1 | tail -n 5 || true)"
echo "$HZ"
echo "$HZ" | grep -Eq 'average rate: [0-9]+' || { echo "FAIL /scan has no measured rate"; fail=1; }
echo "-- one scan header --"
timeout 8 rostopic echo -n1 /scan/header 2>/dev/null || { echo "FAIL /scan has no message"; fail=1; }
echo "-- TF chain --"
if command -v rosrun >/dev/null 2>&1; then
  timeout 8 rosrun tf tf_echo map base_link 2>&1 | head -n 12 || { echo "FAIL map->base_link TF"; fail=1; }
else
  echo "WARN rosrun unavailable; inspect TF in RViz"
fi
echo "-- state bridge --"
curl --fail --max-time 5 http://127.0.0.1:8767/health || { echo "FAIL bridge health"; fail=1; }
curl --fail --max-time 5 http://127.0.0.1:8767/api/snapshot | head -c 1000; echo
echo "-- result --"
if [[ "$fail" -eq 0 ]]; then echo "PASS hardware chain checks"; else echo "BLOCKED hardware chain checks"; fi
exit "$fail"
