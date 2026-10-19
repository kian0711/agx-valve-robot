#!/usr/bin/env python3
"""Nero boot sequence: prepare CAN, enable, and return to a recorded pose."""

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time


HERE = Path(__file__).resolve().parent
TARGET_FILE = HERE / "initial_position.json"
CAN_INTERFACE = "can0"
CAN_BITRATE = 1_000_000
SPEED_PERCENT = 5
MAX_START_ERROR_DEG = 45.0
# A manually dragged, disabled arm can rest slightly beyond the SDK's soft
# limits. Permit only a small overrun while the saved target remains in range.
LIMIT_MARGIN_DEG = 10.0
ARRIVAL_TOLERANCE_DEG = 0.5


def log(message):
    print(message, flush=True)


def prepare_can():
    if os.geteuid() != 0:
        raise RuntimeError("--prepare-can must run as root")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        probe = subprocess.run(
            ["/usr/sbin/ip", "-details", "link", "show", CAN_INTERFACE],
            capture_output=True, text=True,
        )
        if probe.returncode == 0:
            break
        time.sleep(2)
    else:
        raise RuntimeError("can0 did not appear within 60 seconds")

    details = probe.stdout
    if "state UP" in details and re.search(r"\bbitrate 1000000\b", details):
        log("can0 already UP at 1 Mbps")
        return
    if "state UP" in details:
        subprocess.run(["/usr/sbin/ip", "link", "set", CAN_INTERFACE, "down"], check=True)
    subprocess.run(
        ["/usr/sbin/ip", "link", "set", CAN_INTERFACE, "up", "type", "can", "bitrate", str(CAN_BITRATE)],
        check=True,
    )
    # The gs_usb interface may report its old state for a short interval after
    # ip link returns successfully during boot.
    settle_deadline = time.monotonic() + 15
    while time.monotonic() < settle_deadline:
        verify = subprocess.check_output(
            ["/usr/sbin/ip", "-details", "link", "show", CAN_INTERFACE], text=True,
        )
        if "state UP" in verify and re.search(r"\bbitrate 1000000\b", verify):
            log("can0 UP at 1 Mbps")
            return
        time.sleep(0.5)
    raise RuntimeError("can0 did not become UP at 1 Mbps within 15 seconds")


def load_target():
    data = json.loads(TARGET_FILE.read_text(encoding="utf-8"))
    q = data["joint_rad"]
    if data.get("note") != "初始位置" or len(q) != 7:
        raise ValueError("invalid initial-position file")
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in q):
        raise ValueError("initial-position angles must be finite numbers")
    return data, [float(v) for v in q]


def fresh(message, label):
    if message is None or message.hz < 10:
        raise RuntimeError(f"missing/stale {label} feedback")
    return message


def joint_error_deg(actual, target):
    return max(abs(a - b) * 180 / math.pi for a, b in zip(actual, target))


def run_arm(check_only=False):
    # Import after --prepare-can so systemd may run that stage as root without
    # relying on the dog user's site packages.
    from pyAgxArm import AgxArmFactory, create_agx_arm_config, resolve_firmware_profile

    data, target = load_target()
    profile = resolve_firmware_profile("nero", data["firmware"])
    config = create_agx_arm_config(
        robot="nero", comm="can", channel=CAN_INTERFACE,
        firmeware_version=profile,
    )
    for (name, (low, high)), angle in zip(config["joint_limits"].items(), target):
        if not low <= angle <= high:
            raise ValueError(f"saved {name} target is outside configured limits")

    arm = AgxArmFactory.create_arm(config)
    arm.connect()
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            status = arm.get_arm_status()
            leader = arm.get_leader_joint_angles()
            if (status is not None and status.hz >= 10) or (leader is not None and leader.hz >= 10):
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("no live Nero feedback within 60 seconds")

        if check_only:
            log(f"check-only: status_hz={status.hz if status else None}, "
                f"leader_hz={leader.hz if leader else None}, "
                f"enabled={arm.get_joint_enable_status(255)}")
            return

        # Nero firmware >=1.12: set_normal_mode() is a no-op. Follower mode
        # leaves zero-force leader mode and restores normal joint feedback.
        arm.set_follower_mode()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = arm.get_arm_status()
            joints = arm.get_joint_angles()
            if status is not None and status.hz >= 10 and joints is not None and joints.hz >= 10:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("normal feedback did not recover after follower-mode command")

        # Brake-not-released is expected while joints are disabled after boot.
        # Every other abnormal state must stop the unattended sequence.
        if status.msg.arm_status not in (0, 6):
            raise RuntimeError(f"arm status abnormal before enable: {status.msg.arm_status}")
        for (name, (low, high)), angle in zip(config["joint_limits"].items(), joints.msg):
            margin = math.radians(LIMIT_MARGIN_DEG)
            if not low - margin <= angle <= high + margin:
                raise RuntimeError(f"current {name} angle is outside limit safety margin")
        start_error = joint_error_deg(joints.msg, target)
        if start_error > MAX_START_ERROR_DEG:
            raise RuntimeError(
                f"initial-position difference {start_error:.2f} deg exceeds "
                f"{MAX_START_ERROR_DEG:.0f} deg unattended-motion limit"
            )

        arm.set_speed_percent(SPEED_PERCENT)
        if not arm.enable(255, timeout=3.0):
            raise RuntimeError("failed to enable all seven joints")
        # Motor-enable ACK can precede CAN-control and brake feedback by a
        # short interval; require stable live state before issuing move_j.
        enable_deadline = time.monotonic() + 5
        while time.monotonic() < enable_deadline:
            status = arm.get_arm_status()
            if (status is not None and status.hz >= 10
                    and arm.get_joint_enable_status(255)
                    and status.msg.arm_status == 0
                    and status.msg.ctrl_mode == 1):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(
                f"arm did not settle in CAN control after enable: "
                f"mode={status.msg.ctrl_mode if status else None}, "
                f"arm_status={status.msg.arm_status if status else None}, "
                f"enabled={arm.get_joint_enable_status(255)}"
            )
        log(f"all joints enabled; initial-position difference={start_error:.3f} deg")

        if start_error <= ARRIVAL_TOLERANCE_DEG:
            log("already at initial position; no move command sent")
            return

        arm.move_j(target)
        log(f"move_j sent at {SPEED_PERCENT}% speed")
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            time.sleep(0.25)
            status = fresh(arm.get_arm_status(), "arm status")
            joints = fresh(arm.get_joint_angles(), "joint angles")
            if status.msg.arm_status != 0:
                raise RuntimeError(f"arm fault during return: {status.msg.arm_status}")
            error = joint_error_deg(joints.msg, target)
            if error <= ARRIVAL_TOLERANCE_DEG:
                time.sleep(0.5)
                final = fresh(arm.get_joint_angles(), "final joint angles")
                error = joint_error_deg(final.msg, target)
                if error <= ARRIVAL_TOLERANCE_DEG:
                    log(f"initial position reached; max joint error={error:.3f} deg")
                    return
        raise RuntimeError("timed out before reaching initial position")
    finally:
        arm.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare-can", action="store_true")
    group.add_argument("--check-only", action="store_true")
    group.add_argument("--home", action="store_true")
    args = parser.parse_args()
    if args.prepare_can:
        prepare_can()
    else:
        run_arm(check_only=args.check_only)
