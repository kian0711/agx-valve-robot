#!/usr/bin/env bash
# Explicit CI-container setup. Never run this on the robot host.
set -eo pipefail
[[ -f /.dockerenv && "${CI:-}" == true ]] || { echo "CI container required" >&2; exit 2; }
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
source /opt/ros/humble/setup.bash
apt-get update
apt-get install -y --no-install-recommends python3-colcon-common-extensions python3-rosdep   python3-pip python3-pytest python3-pytest-cov python3-coverage git ca-certificates
[[ -e /etc/ros/rosdep/sources.list.d/20-default.list ]] || rosdep init
rosdep update --rosdistro humble
cd "$REPO"
mapfile -t PACKAGE_PATHS < <(colcon list --base-paths src/agx_arm_ros/src   --packages-up-to valve_detector hm_motor_control agx_arm_ctrl --paths-only)
[[ ${#PACKAGE_PATHS[@]} -ge 3 ]]
rosdep install --from-paths "${PACKAGE_PATHS[@]}" --ignore-src --rosdistro humble -y
python3 -m pip install -r ci/requirements.txt
