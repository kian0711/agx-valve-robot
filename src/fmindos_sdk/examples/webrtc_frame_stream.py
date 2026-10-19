#!/usr/bin/env python3
from __future__ import annotations

import asyncio

from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient


SOURCE = "usb"
FRAME_COUNT = 30
TIMEOUT = 10

DRIVER_HOST = "127.0.0.1"
USB_PORT = 9003
GIMBAL_RAW_PORT = 9011
GIMBAL_IR_PORT = 9012
GIMBAL_API_PORT = 9014


async def main() -> int:
    if SOURCE == "usb":
        camera = UsbCameraWebRTCClient(DRIVER_HOST, port=USB_PORT)
        frames = camera.webrtc_frames(count=FRAME_COUNT, timeout=TIMEOUT)
    elif SOURCE == "gimbal-raw":
        gimbal = GimbalWebRTCClient(
            DRIVER_HOST,
            raw_port=GIMBAL_RAW_PORT,
            ir_port=GIMBAL_IR_PORT,
            api_port=GIMBAL_API_PORT,
        )
        frames = gimbal.webrtc_frames("raw", count=FRAME_COUNT, timeout=TIMEOUT)
    elif SOURCE == "gimbal-ir":
        gimbal = GimbalWebRTCClient(
            DRIVER_HOST,
            raw_port=GIMBAL_RAW_PORT,
            ir_port=GIMBAL_IR_PORT,
            api_port=GIMBAL_API_PORT,
        )
        frames = gimbal.webrtc_frames("ir", count=FRAME_COUNT, timeout=TIMEOUT)
    else:
        raise SystemExit(f"unknown source: {SOURCE}")

    async for frame in frames:
        print(frame.pts, frame.width, frame.height)

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
