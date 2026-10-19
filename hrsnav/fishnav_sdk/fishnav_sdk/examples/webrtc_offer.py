#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path

from nav_sdk import GimbalWebRTCClient, UsbCameraWebRTCClient


SOURCE = "usb"
OFFER_SDP_FILE = "./offer.sdp"

DRIVER_HOST = "127.0.0.1"
USB_PORT = 9003
GIMBAL_RAW_PORT = 9011
GIMBAL_IR_PORT = 9012
GIMBAL_API_PORT = 9014


def main() -> int:
    sdp = Path(OFFER_SDP_FILE).read_text(encoding="utf-8")

    if SOURCE == "usb":
        answer = UsbCameraWebRTCClient(DRIVER_HOST, port=USB_PORT).offer(sdp)
    elif SOURCE == "gimbal-raw":
        gimbal = GimbalWebRTCClient(
            DRIVER_HOST,
            raw_port=GIMBAL_RAW_PORT,
            ir_port=GIMBAL_IR_PORT,
            api_port=GIMBAL_API_PORT,
        )
        answer = gimbal.raw_offer(sdp)
    elif SOURCE == "gimbal-ir":
        gimbal = GimbalWebRTCClient(
            DRIVER_HOST,
            raw_port=GIMBAL_RAW_PORT,
            ir_port=GIMBAL_IR_PORT,
            api_port=GIMBAL_API_PORT,
        )
        answer = gimbal.ir_offer(sdp)
    else:
        raise SystemExit(f"unknown source: {SOURCE}")

    print(json.dumps(answer, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
