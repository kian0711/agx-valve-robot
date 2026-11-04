#!/usr/bin/env bash
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
camera_serial=$("$AGX_MODE_CLI" site-get camera_serial)
camera_product=$("$AGX_MODE_CLI" site-get camera_product)
exec ros2 launch orbbec_camera ob_camera.launch.py camera_name:=camera serial_number:="$camera_serial" product_id:="$camera_product" enable_point_cloud:=true enable_colored_point_cloud:=true enable_ir:=false color_width:=640 color_height:=480 color_fps:=30 color_format:=MJPG depth_width:=640 depth_height:=400 depth_fps:=30 depth_format:=Y11
