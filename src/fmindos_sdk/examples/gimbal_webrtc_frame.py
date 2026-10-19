#!/usr/bin/env python3
from __future__ import annotations

from nav_sdk import GimbalWebRTCClient


DRIVER_HOST = "127.0.0.1"
RAW_PORT = 9011
IR_PORT = 9012
API_PORT = 9014

STREAM = "raw"
TARGET = f"/tmp/gimbal-{STREAM}-webrtc-frame.jpg"


def main() -> None:
    gimbal = GimbalWebRTCClient(DRIVER_HOST, raw_port=RAW_PORT, ir_port=IR_PORT, api_port=API_PORT)
    print(gimbal.save_webrtc_frame(TARGET, stream=STREAM))


if __name__ == "__main__":
    main()
