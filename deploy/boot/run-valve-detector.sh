#!/usr/bin/env bash
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
exec "$AGX_WORKSPACE/install/valve_detector/lib/valve_detector/valve_detector" \
  --ros-args \
  --params-file "$AGX_WORKSPACE/install/valve_detector/share/valve_detector/config/valve_detector.yaml" \
  -p image_topic:=/camera/color/image_raw
