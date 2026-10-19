"""Read-only SSH test for one hold-jog segment; never executes motion."""

import argparse
import queue
import time

from app import SSHBridge


def wait_for(events, wanted, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            event = events.get(timeout=2.0)
        except queue.Empty:
            continue
        if event.get("type") == wanted:
            return event
        if event.get("type") == "disconnected":
            raise RuntimeError("SSH bridge disconnected")
    raise TimeoutError(f"No {wanted} response")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="192.168.10.45")
    parser.add_argument("--user", default="dog")
    parser.add_argument("--workspace", default="/home/dog/agx_arm_ws")
    args = parser.parse_args()
    events = queue.Queue()
    bridge = SSHBridge(events)
    bridge.start(args.host, args.user, args.workspace)
    try:
        for axis, name, step_mm, step_deg, speed_mm_s, speed_deg_s, min_duration in (
            (0, "X+ 30 mm", 30.0, 1.0, 5.0, 3.0, 6.0),
            (3, "Roll+ 10 deg", 2.0, 10.0, 5.0, 3.0, 10.0 / 3.0),
        ):
            while True:
                state = wait_for(events, "telemetry")
                if state.get("fresh") and state.get("moveit"):
                    break
            bridge.send({"cmd": "jog_preview", "seq": axis + 1, "axis": axis,
                         "direction": 1, "step_mm": step_mm, "step_deg": step_deg,
                         "speed_mm_s": speed_mm_s, "speed_deg_s": speed_deg_s})
            result = wait_for(events, "plan")
            if not result.get("ok"):
                raise RuntimeError(f"{name}: {result.get('message')}")
            if result["duration_s"] + 0.001 < min_duration:
                raise RuntimeError(f"{name}: trajectory was not slowed to requested speed")
            print(f"PREVIEW_ONLY_OK {name}: points={result['points']} duration_s={result['duration_s']} max_joint_deg={result['max_joint_deg']}")
    finally:
        bridge.close()


if __name__ == "__main__":
    main()
