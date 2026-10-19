#!/usr/bin/env python3
from __future__ import annotations

import json

from nav_sdk import GimbalWebRTCClient


DRIVER_HOST = "127.0.0.1"
RAW_PORT = 9011
IR_PORT = 9012
API_PORT = 9014

RAW_TARGET = "/tmp/gimbal-raw.jpg"
IR_TARGET = "/tmp/gimbal-ir.jpg"

# Set this to True only when the gimbal is in a safe place to move.
CONFIRM_GIMBAL_MOVE = False


def main() -> None:
    gimbal = GimbalWebRTCClient(DRIVER_HOST, raw_port=RAW_PORT, ir_port=IR_PORT, api_port=API_PORT)
    print(json.dumps(gimbal.pose(), ensure_ascii=False, indent=2))
    print(json.dumps(gimbal.cameras_status(), ensure_ascii=False, indent=2))

    print(gimbal.save_snapshot(RAW_TARGET, stream="raw"))
    print(gimbal.save_snapshot(IR_TARGET, stream="ir"))

    if CONFIRM_GIMBAL_MOVE:
        print(json.dumps(gimbal.center(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
