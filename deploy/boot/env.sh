#!/usr/bin/env bash
# Shared by deployed launchers; never source this file during validation.
AGX_WORKSPACE=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
AGX_WORKSPACE=${AGX_WS:-$AGX_WORKSPACE}
export AGX_WS="$AGX_WORKSPACE"
# Colcon normally chains Humble already. Keep the explicit underlay for
# workspaces generated without it, and never launch against another distro.
if ! grep -Fxq 'COLCON_CURRENT_PREFIX="/opt/ros/humble"' "$AGX_WORKSPACE/install/setup.bash"; then
  source /opt/ros/humble/setup.bash
fi
source "$AGX_WORKSPACE/install/setup.bash"
if [ "${ROS_DISTRO:-}" != humble ] || ! command -v ros2 >/dev/null; then
  echo 'ROS Humble environment unavailable' >&2
  return 2
fi
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export AGX_SYSTEMD_MANAGED=1
AGX_MODE_CLI="$AGX_WORKSPACE/install/valve_detector/lib/valve_detector/agx-mode"
# One validated read replaces repeated Python entry-point startup. Never eval
# configuration output, and never continue after a driver/site validation error.
AGX_BOOT_VALUES=$(python3 "$AGX_WORKSPACE/deploy/boot/startup_values.py" --profile "${AGX_BOOT_PROFILE:-default}") || return 2
mapfile -t AGX_STARTUP_VALUES <<< "$AGX_BOOT_VALUES"
case "${AGX_BOOT_PROFILE:-default}" in
  default) expected_fields=2 ;;
  driver) expected_fields=7 ;;
  camera) expected_fields=4 ;;
  *) return 2 ;;
esac
[ "${#AGX_STARTUP_VALUES[@]}" -eq "$expected_fields" ] || return 2
AGX_STARTUP_MODE=${AGX_STARTUP_VALUES[0]}
AGX_LOG_LEVEL=${AGX_STARTUP_VALUES[1]}
unset AGX_BOOT_VALUES expected_fields
export AGX_STARTUP_MODE AGX_LOG_LEVEL
printf 'AGX startup mode=%s log_level=%s\n' "$AGX_STARTUP_MODE" "$AGX_LOG_LEVEL" >&2
