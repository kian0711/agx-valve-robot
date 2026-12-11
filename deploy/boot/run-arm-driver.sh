#!/usr/bin/env bash
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
arm_can_port=$("$AGX_MODE_CLI" site-get arm_can_port)
arm_type=$("$AGX_MODE_CLI" site-get arm_type)
effector_type=$("$AGX_MODE_CLI" site-get effector_type)
fw_version=$("$AGX_MODE_CLI" site-get fw_version)
while :; do
  exit_stamp=$(systemctl show nero-initial-position.service -p ExecMainExitTimestampMonotonic --value)
  if [ "${exit_stamp:-0}" -gt 0 ] && ! systemctl is-active --quiet nero-initial-position.service && ip link show can0 2>/dev/null | grep -q '<[^>]*UP'; then break; fi
  sleep 2
done
speed_percent=$("$AGX_MODE_CLI" speed-percent)
# Preserve the original can0 wait above; also require the configured channel UP.
until ip link show "$arm_can_port" 2>/dev/null | grep -q '<[^>]*UP'; do sleep 2; done
# Keep telemetry at the 100 Hz jog sampler rate for Nero; avoid redundant
# 200 Hz ROS publication competing with the unchanged 50 ms output watchdog.
feedback_rate=200
if [ "$arm_type" = "nero" ]; then feedback_rate=100; fi
exec ros2 launch agx_arm_ctrl start_single_agx_arm.launch.py can_port:="$arm_can_port" arm_type:="$arm_type" effector_type:="$effector_type" fw_version:="$fw_version" pub_rate:="$feedback_rate" auto_enable:=false control_enabled:=false speed_percent:="$speed_percent" log_level:="${AGX_LOG_LEVEL/warning/warn}"
