#!/usr/bin/env bash
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
exec "$AGX_WORKSPACE/install/hm_motor_control/lib/hm_motor_control/hm_motor_node"
