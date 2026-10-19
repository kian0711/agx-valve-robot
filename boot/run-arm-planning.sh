#!/usr/bin/env bash
set -e
source /opt/ros/humble/setup.bash
source /home/dog/agx_arm_ws/install/setup.bash
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export AGX_SYSTEMD_MANAGED=1
exec ros2 run valve_detector planning_boot
