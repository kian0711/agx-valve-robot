#!/usr/bin/env bash
set -e
source /opt/ros/humble/setup.bash
source /home/dog/agx_arm_ws/install/setup.bash
export AMENT_PREFIX_PATH="/home/dog/agx_arm_ws/install/hm_motor_control:${AMENT_PREFIX_PATH:-}"
export PYTHONPATH="/home/dog/agx_arm_ws/install/hm_motor_control/lib/python3.10/site-packages:${PYTHONPATH:-}"
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
exec ros2 run hm_motor_control hm_motor_node
