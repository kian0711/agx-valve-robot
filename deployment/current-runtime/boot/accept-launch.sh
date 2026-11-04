#!/usr/bin/env bash
set -euo pipefail
script=${1:?approved launcher required}; shift
case "$script" in
 /home/dog/agx_arm_accept_20261020/deploy/boot/run-arm-driver.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-arm-planning.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-arm-servo.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-camera.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-valve-detector.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-web.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-motor.sh|/home/dog/agx_arm_accept_20261020/deploy/boot/run-oneshot.sh) ;;
 *) echo 'Unapproved acceptance launcher' >&2; exit 2;;
esac
unset AMENT_PREFIX_PATH COLCON_PREFIX_PATH CMAKE_PREFIX_PATH PYTHONPATH ROS_PACKAGE_PATH
accept_libraries=()
IFS=: read -r -a accept_previous_libraries <<< "${LD_LIBRARY_PATH:-}"
for accept_entry in "${accept_previous_libraries[@]}"; do
 case "$accept_entry" in /home/dog/agx_arm_ws/*|/home/dog/ros2_ws/*|/home/dog/agx_arm_accept_20261020/*|'') ;; *) accept_libraries+=("$accept_entry");; esac
done
LD_LIBRARY_PATH=$(IFS=:; echo "${accept_libraries[*]}")
export LD_LIBRARY_PATH PYTHONDONTWRITEBYTECODE=1
exec /bin/bash "$script" "$@"
