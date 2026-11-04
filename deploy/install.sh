#!/usr/bin/env bash
# Manual entry point. Never invokes systemctl, launchers, or robot hardware.
set -eu
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -eq 1 ] && [ "$1" = "--init-web-token" ]; then
  exec python3 -B "$script_dir/init_web_token.py" --create
fi
exec python3 -B "$script_dir/install_files.py" "$@"
