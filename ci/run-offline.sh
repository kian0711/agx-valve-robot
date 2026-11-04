#!/usr/bin/env bash
# Build and test only; never launch nodes or manipulate systemd/CAN.
set -eo pipefail
MODE=${1:?usage: bash ci/run-offline.sh production-or-debug /tmp/work-root}
WORK=$(realpath -m "${2:?temporary work root required}")
case "$MODE" in production|debug) ;; *) echo "Invalid startup mode" >&2; exit 2;; esac
case "$WORK" in /tmp/*) ;; *) echo "All outputs must be under /tmp" >&2; exit 2;; esac
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
source /opt/ros/humble/setup.bash
export PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export AGX_MODE="$MODE" ROS_LOCALHOST_ONLY=1
mkdir -p "$WORK/reports/$MODE"
cd "$REPO"
if [[ "${AGX_CI_REUSE_BUILD:-0}" != 1 ]]; then
  colcon --log-base "$WORK/log-build" build --base-paths src/agx_arm_ros/src     --packages-up-to valve_detector hm_motor_control agx_arm_ctrl     --build-base "$WORK/build" --install-base "$WORK/install"     --executor sequential --event-handlers console_direct+     --cmake-args -DBUILD_TESTING=OFF
fi
source "$WORK/install/setup.bash"
# CMake packages carry no application tests. All Python suites run via colcon.
# Force pytest so empty newly split packages do not fall back to setup.py test.
status=0
colcon --log-base "$WORK/log-test-$MODE" test --base-paths src/agx_arm_ros/src   --packages-select valve_detector hm_motor_control agx_arm_ctrl   --build-base "$WORK/build" --install-base "$WORK/install"   --test-result-base "$WORK/results-$MODE" --executor sequential   --event-handlers console_direct+ --return-code-on-test-failure   --python-testing pytest --pytest-args   " -p" " pytest_cov.plugin" " -p" " no:cacheprovider"   " --agx-startup-mode=$MODE"   " --agx-isolation-log=$WORK/reports/$MODE/isolation.jsonl"   " --cov-reset" " --cov=agx_studio_common" " --cov=valve_perception"   " --cov=agx_arm_bridge" " --cov=agx_chassis_bridge" " --cov=agx_task_workflow"   " --cov=agx_studio_web" " --cov=hm_motor_control" " --cov=agx_arm_ctrl"   " --cov-branch" || status=$?
colcon test-result --test-result-base "$WORK/results-$MODE" --all --verbose || status=$?
python3 -B "$REPO/ci/report.py" "$WORK" "$MODE" || status=$?
exit "$status"
