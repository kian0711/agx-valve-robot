#!/bin/sh
# Runtime reconnect loop; secrets are read from the private config by the child.
trap 'exit 0' TERM INT
while true; do
    /usr/bin/python3 -B /root/agx-video-upload/tools/cloud_video_tunnel.py --config /root/agx-video-upload/private/config.json --role "${1:-video}"
    sleep 15
done
