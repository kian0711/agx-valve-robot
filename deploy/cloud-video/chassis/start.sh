#!/bin/sh
set -eu
cd /root/agx-video-upload
if .venv/bin/supervisorctl -c supervisor.conf pid >/dev/null 2>&1; then
    exec .venv/bin/supervisorctl -c supervisor.conf status
fi
exec .venv/bin/supervisord -c supervisor.conf
