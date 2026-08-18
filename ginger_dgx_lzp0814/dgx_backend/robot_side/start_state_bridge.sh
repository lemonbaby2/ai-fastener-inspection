#!/usr/bin/env bash
set -eo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source /opt/ros/melodic/setup.bash
source /vendor/ginger_robot/install/setup.bash

cd "$ROOT"
exec python3 ginger_state_bridge.py
