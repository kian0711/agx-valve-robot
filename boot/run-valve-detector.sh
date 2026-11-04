#!/usr/bin/env bash
set -e
exec /bin/bash "$(dirname -- "${BASH_SOURCE[0]}")/../deploy/boot/run-valve-detector.sh" "$@"
