#!/usr/bin/env bash
# Shared by deployed launchers; never source this file during validation.
AGX_WORKSPACE=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
AGX_WORKSPACE=${AGX_WS:-$AGX_WORKSPACE}
export AGX_WS="$AGX_WORKSPACE"
source /opt/ros/humble/setup.bash
source "$AGX_WORKSPACE/install/setup.bash"
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export AGX_SYSTEMD_MANAGED=1
AGX_MODE_CLI="$AGX_WORKSPACE/install/valve_detector/lib/valve_detector/agx-mode"
# Separate assignment: export must not hide a failed command substitution.
AGX_STARTUP_MODE=$("$AGX_MODE_CLI" get) || AGX_STARTUP_MODE=production
AGX_LOG_LEVEL=$("$AGX_MODE_CLI" log-level) || AGX_LOG_LEVEL=info
export AGX_STARTUP_MODE AGX_LOG_LEVEL
printf 'AGX startup mode=%s log_level=%s\n' "$AGX_STARTUP_MODE" "$AGX_LOG_LEVEL" >&2
