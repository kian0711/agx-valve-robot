#!/usr/bin/env bash
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
exec ros2 launch valve_detector continuous_servo.launch.py
