#!/usr/bin/env bash
set -e
source /opt/ros/humble/setup.bash
source /home/dog/agx_arm_ws/install/setup.bash
export ROS_DOMAIN_ID=0
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export AGX_SYSTEMD_MANAGED=1
exec ros2 launch orbbec_camera ob_camera.launch.py camera_name:=camera serial_number:=CC1N16203VW product_id:=0x0657 enable_point_cloud:=true enable_colored_point_cloud:=true enable_ir:=false color_width:=640 color_height:=480 color_fps:=30 color_format:=MJPG depth_width:=640 depth_height:=400 depth_fps:=30 depth_format:=Y11
