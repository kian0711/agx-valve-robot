#!/usr/bin/env python3
from __future__ import annotations

from nav_sdk import UsbCameraWebRTCClient


DRIVER_HOST = "127.0.0.1"
DRIVER_PORT = 9003
TARGET = "./usb-camera-webrtc-frame.jpg"


def main() -> None:
    camera = UsbCameraWebRTCClient(DRIVER_HOST, port=DRIVER_PORT)
    print(camera.save_webrtc_frame(TARGET))


if __name__ == "__main__":
    main()
