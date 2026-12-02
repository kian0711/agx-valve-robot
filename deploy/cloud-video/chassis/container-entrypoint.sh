#!/bin/sh
# Configure this as the container's startup command from its existing manager.
set -eu
cd /root/agx-video-upload
exec .venv/bin/supervisord -n -c supervisor-container.conf
