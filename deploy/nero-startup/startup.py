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
TARGET_FILE = HERE.parents[1] / "runtime-private/config/initial_position.json"
CAN_INTERFACE = "can0"
CAN_BITRATE = 1_000_000
SPEED_PERCENT = 5
MAX_START_ERROR_DEG = 45.0
# A manually dragged, disabled arm can rest slightly beyond the SDK's soft
# limits. Permit only a small overrun while the saved target remains in range.
LIMIT_MARGIN_DEG = 10.0
ARRIVAL_TOLERANCE_DEG = 0.5
MAX_SEED_CORRECTION_DEG = 3.0
MAX_NEAR_HOME_TOTAL_DEG = 10.0


class AlignmentEnvelopeExceeded(RuntimeError):
    pass


def cold_alignment(actual, stow, commissioned, model, sdk):
    """Keep the existing SDK envelope. Only the measured inward correction
    can be sent here; the ROS planner still owns all subsequent returns.
    """
    def errors(reference):
        return [round(math.degrees(q-r), 3) for q, r in zip(actual, reference)]

    report = {'stow_delta_deg': errors(stow)}
    if commissioned is not None:
        if len(commissioned) != 7 or not all(math.isfinite(q) for q in commissioned):
            raise ValueError('invalid commissioned pose')
        report['ready_delta_deg'] = errors(commissioned)
    log('COLD_BOOT_REFERENCES ' + json.dumps(report))
    try:
        return preparation_target(actual, stow, model, sdk)
    except AlignmentEnvelopeExceeded:
        # Near the commissioned unfolded pose J7 differs from stow by ~70°.
        # Only accept its small neighbourhood, never a far folded wrist.
        if (commissioned is None or joint_error_deg(actual, stow) <= MAX_START_ERROR_DEG
                or math.degrees(math.dist(actual, commissioned)) > MAX_NEAR_HOME_TOTAL_DEG):
            raise
        target, strategy = preparation_target(actual, commissioned, model, sdk)
        if any(abs(t-r) > abs(q-r)+1e-9 for q,t,r in zip(actual,target,commissioned)):
            raise AlignmentEnvelopeExceeded('alignment moves away from commissioned pose')
        return target, 'near verified operator initial pose: ' + strategy


def preparation_target(actual, home, model_limits, sdk_limits):
    """Align only out-of-bounds joints before planning the full home return."""
    names = [f'joint{i}' for i in range(1,8)]
    if len(actual)!=7 or len(home)!=7 or set(model_limits)!=set(names):
        raise ValueError('invalid home preparation dimensions')
    if not all(math.isfinite(v) for v in [*actual,*home]):
        raise ValueError('nonfinite home preparation feedback')
    for name, q in zip(names,home):
        lo=max(model_limits[name][0],sdk_limits[name][0])
        hi=min(model_limits[name][1],sdk_limits[name][1])
        if not lo<=q<=hi:
            raise ValueError('recorded home is outside joint limits')
    try:
        return planning_seed_target(actual,model_limits,sdk_limits), 'small limit alignment only'
    except AlignmentEnvelopeExceeded:
        # Offline dragging may move multiple joints beyond the planning model.
        # Use the established SDK start envelope, not proximity to the home pose
        # as a substitute for checking the actual limit overrun.
        if joint_error_deg(actual,home)>MAX_START_ERROR_DEG:
            raise AlignmentEnvelopeExceeded('outside recorded startup envelope; manual inspection required')
        allowances=[]
        for name,value in zip(names,actual):
            lo,hi=sdk_limits[name];model_lo,model_hi=model_limits[name]
            mismatch=max(abs(lo-model_lo),abs(hi-model_hi))
            if mismatch>math.radians(1):
                raise ValueError('SDK and model limits disagree; check calibration')
            if not lo-math.radians(LIMIT_MARGIN_DEG)<=value<=hi+math.radians(LIMIT_MARGIN_DEG):
                raise AlignmentEnvelopeExceeded('outside SDK startup limit margin; manual inspection required')
            allowances.append(LIMIT_MARGIN_DEG+math.degrees(mismatch)+.5)
        target=planning_seed_target(actual,model_limits,sdk_limits,
            total_limit_deg=math.sqrt(sum(v*v for v in allowances)),joint_limit_deg=max(allowances))
        return target,'validated startup inward-only alignment'


def planning_seed_target(actual, model_limits, sdk_limits, *, total_limit_deg=MAX_SEED_CORRECTION_DEG, joint_limit_deg=None):
    """Only bring a small soft-limit overrun back inside, never home blindly."""
    names = [f'joint{i}' for i in range(1, 8)]
    if len(actual) != 7 or set(model_limits) != set(names):
        raise ValueError('invalid planning alignment dimensions')
    target = []
    for name, value in zip(names, actual):
        lo = max(model_limits[name][0], sdk_limits[name][0])
        hi = min(model_limits[name][1], sdk_limits[name][1])
        margin = math.radians(.5)
        if not math.isfinite(value) or not lo + margin < hi - margin:
            raise ValueError('invalid alignment feedback or limits')
        target.append(max(lo + margin, min(hi - margin, value)) if not lo <= value <= hi else value)
    correction = math.sqrt(sum((a-b)**2 for a,b in zip(actual,target)))
    if joint_limit_deg is not None and joint_error_deg(actual,target)>joint_limit_deg:
        raise AlignmentEnvelopeExceeded('soft-limit alignment exceeds per-joint limit; manual inspection required')
    if correction > math.radians(total_limit_deg):
        raise AlignmentEnvelopeExceeded(f'soft-limit alignment exceeds {total_limit_deg:g} deg; manual inspection required')
    return target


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


def run_arm(check_only=False, seed_limits=None, prepare_planning=False, guard=None, recover_boot_fault=False, commissioned=None, verify_alignment=None):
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
    moving = False
    try:
        if guard: guard()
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

        # A Jetson-only restart can leave the arm enabled. In that case
        # only verify the pinned ready pose. Never change mode or move it.
        if (recover_boot_fault and verify_alignment and commissioned is not None
                and status is not None and status.msg.arm_status == 0
                and status.msg.ctrl_mode == 1 and arm.get_joint_enable_status(255)):
            log('COLD_BOOT_STAGE checking_already_enabled_pose')
            return verify_alignment(arm, commissioned)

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

        if recover_boot_fault:
            from boot_health import recover_boot_communication
            recover_boot_communication(arm, guard)
            status = fresh(arm.get_arm_status(), "post-recovery arm status")
            joints = fresh(arm.get_joint_angles(), "post-recovery joint angles")

        # Brake-not-released is expected while joints are disabled after boot.
        # Every other abnormal state must stop the unattended sequence.
        if status.msg.arm_status not in (0, 6):
            raise RuntimeError(f"arm status abnormal before enable: {status.msg.arm_status}")
        for (name, (low, high)), angle in zip(config["joint_limits"].items(), joints.msg):
            margin = math.radians(LIMIT_MARGIN_DEG)
            if not low - margin <= angle <= high + margin:
                raise RuntimeError(f"current {name} angle is outside limit safety margin")
        if seed_limits is not None:
            if prepare_planning:
                if recover_boot_fault:
                    target, strategy = cold_alignment(
                        joints.msg, target, commissioned, seed_limits, config['joint_limits'])
                else:
                    target, strategy = preparation_target(joints.msg,target,seed_limits,config['joint_limits'])
                log('Planning preparation strategy: '+strategy)
            else:
                target = planning_seed_target(joints.msg, seed_limits, config['joint_limits'])
                log('Planning alignment only; full home return requires MoveIt')
        start_error = joint_error_deg(joints.msg, target)
        if start_error > MAX_START_ERROR_DEG:
            raise RuntimeError(
                f"initial-position difference {start_error:.2f} deg exceeds "
                f"{MAX_START_ERROR_DEG:.0f} deg unattended-motion limit"
            )

        if guard: guard()
        arm.set_speed_percent(SPEED_PERCENT)
        # Follower mode can still report linkage input (0x6). Select the
        # documented joint motion mode before waiting for CAN-control ACK.
        arm.set_motion_mode(arm.OPTIONS.MOTION_MODE.J)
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

        tolerance = .1 if seed_limits is not None else ARRIVAL_TOLERANCE_DEG
        if start_error <= tolerance:
            log("already at target; no move command sent")
            return verify_alignment(arm, target) if verify_alignment else None

        moving = True
        if guard: guard()
        arm.move_j(target)
        log(f"move_j sent at {SPEED_PERCENT}% speed")
        deadline = time.monotonic() + 90
        next_guard_at = 0.
        while time.monotonic() < deadline:
            time.sleep(0.25)
            if guard and time.monotonic() >= next_guard_at:
                guard()
                next_guard_at = time.monotonic()+1.
            status = fresh(arm.get_arm_status(), "arm status")
            joints = fresh(arm.get_joint_angles(), "joint angles")
            if status.msg.arm_status != 0:
                raise RuntimeError(f"arm fault during return: {status.msg.arm_status}")
            error = joint_error_deg(joints.msg, target)
            if error <= tolerance:
                time.sleep(0.5)
                final = fresh(arm.get_joint_angles(), "final joint angles")
                error = joint_error_deg(final.msg, target)
                if error <= tolerance:
                    log(f"initial position reached; max joint error={error:.3f} deg")
                    moving = False
                    return verify_alignment(arm, target) if verify_alignment else None
        raise RuntimeError("timed out before reaching initial position")
    except BaseException:
        if moving:
            arm.electronic_emergency_stop()
        raise
    finally:
        arm.disconnect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare-can", action="store_true")
    group.add_argument("--check-only", action="store_true")
    group.add_argument("--home", action="store_true")
    group.add_argument("--align-planning", action="store_true")
    group.add_argument("--prepare-planning", action="store_true")
    parser.add_argument("--limits-json")
    args = parser.parse_args()
    if args.prepare_can:
        prepare_can()
    else:
        if (args.align_planning or args.prepare_planning) and not args.limits_json:
            parser.error('planning preparation requires --limits-json')
        run_arm(check_only=args.check_only,
                seed_limits=json.loads(args.limits_json) if args.align_planning or args.prepare_planning else None,
                prepare_planning=args.prepare_planning)
