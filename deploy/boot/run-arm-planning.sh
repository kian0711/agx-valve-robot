#!/usr/bin/env bash
set -e
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
# Same installed entry point, without a second CLI process and package scan.
exec "$AGX_WORKSPACE/install/valve_detector/lib/valve_detector/planning_boot"
