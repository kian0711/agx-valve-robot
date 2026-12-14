#!/usr/bin/env bash
set -e
# Keep USB camera load explicit; rgb-preview leaves depth and point clouds off.
registration=()
case "${AGX_CAMERA_PROFILE:-full}" in
  full) camera_depth=true; camera_cloud=true; camera_fps=30 ;;
  rgbd-registered) camera_depth=true; camera_cloud=false; camera_fps=30; registration=(depth_registration:=true) ;;
  rgb-preview) camera_depth=false; camera_cloud=false; camera_fps=15 ;;
  *) echo "Unsupported AGX_CAMERA_PROFILE" >&2; exit 2 ;;
esac
AGX_BOOT_PROFILE=camera
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
camera_serial=${AGX_STARTUP_VALUES[2]}
camera_product=${AGX_STARTUP_VALUES[3]}
exec python3 "$AGX_WORKSPACE/deploy/hardware/camera_usb_guard.py" -- ros2 launch orbbec_camera ob_camera.launch.py camera_name:=camera serial_number:="$camera_serial" product_id:="$camera_product" enable_depth:="$camera_depth" enable_point_cloud:="$camera_cloud" enable_colored_point_cloud:="$camera_cloud" enable_ir:=false color_width:=640 color_height:=480 color_fps:="$camera_fps" color_format:=MJPG depth_width:=640 depth_height:=400 depth_fps:=30 depth_format:=Y11 "${registration[@]}"
