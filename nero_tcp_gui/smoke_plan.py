"""Read-only integration smoke test: connects and asks MoveIt to plan 5 mm.

This script never sends an execute or direct arm-control command.
"""

import argparse
import queue
import time

from app import SSHBridge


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
        deadline = time.monotonic() + 15.0
        snapshot = None
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=2.0)
            except queue.Empty:
                continue
            if event.get("type") == "telemetry" and event.get("fresh") and event.get("moveit"):
                snapshot = event
                break
            if event.get("type") == "disconnected":
                raise RuntimeError("SSH bridge disconnected before feedback")
        if snapshot is None:
            raise TimeoutError("No fresh ROS feedback or MoveIt action server")
        target = {"p": list(snapshot["p"]), "q": list(snapshot["q"])}
        target["p"][0] += 0.005
        bridge.send({"cmd": "plan", "seq": 1, "target": target})
        deadline = time.monotonic() + 18.0
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=2.0)
            except queue.Empty:
                continue
            if event.get("type") == "plan":
                if not event.get("ok"):
                    raise RuntimeError(event.get("message", "MoveIt plan failed"))
                if event.get("start_joints") != 7:
                    raise RuntimeError("MoveIt plan is missing the seven Nero start joints")
                print(f"PLAN_ONLY_OK points={event['points']} start_joints=7 max_joint_deg={event['max_joint_deg']}")
                print("START_DIFF_DEG", event.get("start_diff_deg"))
                if max(abs(value) for value in event["start_diff_deg"].values()) > 0.25:
                    raise RuntimeError("Planning first point differs from current feedback")
                bridge.send({"cmd": "check_execute", "seq": 1})
                break
            if event.get("type") == "disconnected":
                raise RuntimeError("SSH bridge disconnected during planning")
        else:
            raise TimeoutError("MoveIt plan did not return")
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=2.0)
            except queue.Empty:
                continue
            if event.get("type") == "execute_check":
                if not event.get("ok"):
                    raise RuntimeError(event.get("message", "Execution start check failed"))
                print(f"EXECUTE_PREFLIGHT_OK deviation_deg={event['start_deviation_deg']}")
                return
        raise TimeoutError("Execution preflight did not return")
    finally:
        bridge.close()


if __name__ == "__main__":
    main()
