"""Gripper check. Default is read-only; --execute sends one +5 mm command."""

import argparse
import queue
import time

from app import SSHBridge


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="192.168.10.45")
    parser.add_argument("--user", default="dog")
    parser.add_argument("--workspace", default="/home/dog/agx_arm_ws")
    parser.add_argument("--execute", action="store_true",
                        help="Physically open the gripper by up to 5 mm at 0.5 N")
    parser.add_argument("--max-preview", action="store_true",
                        help="Read the device maximum range without moving")
    parser.add_argument("--max-execute", action="store_true",
                        help="Physically open in 5 mm steps to device maximum")
    args = parser.parse_args()
    if sum((args.execute, args.max_preview, args.max_execute)) > 1:
        parser.error("Choose only one execution or preview mode")
    events = queue.Queue()
    bridge = SSHBridge(events)
    bridge.start(args.host, args.user, args.workspace)
    try:
        deadline = time.monotonic() + 12.0
        gripper = None
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=2.0)
            except queue.Empty:
                continue
            if event.get("type") == "telemetry" and (event.get("gripper") or {}).get("fresh"):
                gripper = event["gripper"]
                break
        if gripper is None:
            raise TimeoutError("No live gripper feedback")
        bridge.send({"cmd": "gripper_max_preview", "seq": "range"})
        deadline = time.monotonic() + 5.0
        maximum = None
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=2.0)
            except queue.Empty:
                continue
            if event.get("type") == "gripper":
                if event.get("state") != "max_preview":
                    raise RuntimeError(event.get("message", "Maximum range query failed"))
                maximum = float(event["max_mm"])
                break
        if maximum is None:
            raise TimeoutError("No maximum range response")
        if args.max_preview:
            print(f"GRIPPER_MAX_PREVIEW_OK current={gripper['width_mm']:.2f}mm max={maximum:.0f}mm")
            return
        if args.max_execute:
            bridge.send({"cmd": "gripper_max", "seq": 1, "clearance_confirmed": True})
        else:
            if gripper["width_mm"] >= maximum - 0.8:
                if args.execute:
                    raise RuntimeError("Gripper is already at maximum; no opening command sent")
                target = round(max(0.0, gripper["width_mm"] - 5.0), 3)
            else:
                target = round(min(maximum, gripper["width_mm"] + 5.0), 3)
            bridge.send({"cmd": "gripper_command" if args.execute else "gripper_preview", "seq": 1,
                         "target_mm": target, "force_n": 0.5})
        deadline = time.monotonic() + (90.0 if args.max_execute else 7.0 if args.execute else 5.0)
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=2.0)
            except queue.Empty:
                continue
            if event.get("type") == "gripper":
                if args.max_execute:
                    if event.get("state") in ("sent", "progress"):
                        if event.get("state") == "progress":
                            print(event.get("message", "opening"))
                        continue
                    if event.get("state") != "reached":
                        raise RuntimeError(event.get("message", "Maximum opening failed"))
                    print(f"GRIPPER_MAX_LIVE_OK measured={event['width_mm']:.2f}mm")
                    return
                if args.execute:
                    if event.get("state") == "sent":
                        continue
                    if event.get("state") != "reached":
                        raise RuntimeError(event.get("message", "Gripper did not reach target"))
                    print(f"GRIPPER_LIVE_OK target={target:.2f}mm measured={event['width_mm']:.2f}mm")
                    return
                if event.get("state") != "preview":
                    raise RuntimeError(event.get("message", "Gripper preview failed"))
                raw = bytes.fromhex(event["data"])
                assert event["can_id"] == "0x159"
                assert int.from_bytes(raw[:4], "big", signed=True) == round(target * 1000)
                assert int.from_bytes(raw[4:6], "big") == 500
                assert raw[6:] == bytes((1, 0))
                print(f"GRIPPER_PREVIEW_OK current={gripper['width_mm']:.2f}mm target={target:.2f}mm frame={raw.hex()}")
                return
        raise TimeoutError("No gripper response")
    finally:
        bridge.close()


if __name__ == "__main__":
    main()
