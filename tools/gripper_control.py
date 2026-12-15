#!/usr/bin/env python3
"""Direct control for this site's calibrated Nero / JXB2 V2.0.7 100 mm gripper."""
import argparse
import json
import math
import time
from pathlib import Path

FAULTS = ('voltage_too_low', 'motor_overheating', 'driver_overcurrent',
          'driver_overheating', 'sensor_status', 'driver_error_status')


def read_state(arm, gripper, baseline=None):
    status, joints, grip = arm.get_arm_status(), arm.get_joint_angles(), gripper.get_gripper_status()
    if any(x is None or x.hz < 10 for x in (status, joints, grip)):
        raise RuntimeError('Missing or stale feedback')
    if status.msg.arm_status != 0 or status.msg.ctrl_mode != 1:
        raise RuntimeError('Arm must be healthy and in CAN control')
    q = list(joints.msg)
    if len(q) != 7 or not all(math.isfinite(v) for v in q):
        raise RuntimeError('Invalid joint feedback')
    if baseline is not None and max(abs(a-b) for a,b in zip(q, baseline)) > .003:
        raise RuntimeError('Arm moved during gripper operation')
    return {**gripper_sample(grip), 'joints': q}


def gripper_sample(grip):
    """Decode feedback only. Motion callers must still use read_state()."""
    if grip is None or not math.isfinite(grip.hz) or grip.hz < 10:
        raise RuntimeError('Missing or stale gripper feedback')
    msg = grip.msg
    if msg.mode != 'width' or not math.isfinite(msg.value) or not -.001 <= msg.value <= .101:
        raise RuntimeError('Invalid gripper width/mode')
    if any(getattr(msg.foc_status, f) for f in FAULTS):
        raise RuntimeError('Gripper reports a fault')
    # The vendor V2.0.7 UI calls bit 7 stall_protect, while pyAgxArm calls it
    # homing_status. Do not use an unset bit as proof that calibration failed.
    if msg.foc_status.homing_status:
        raise RuntimeError('Gripper status bit 7 asserted; inspect vendor diagnostics')
    return {'width_mm': msg.value * 1000, 'force_n': msg.force,
            'enabled': bool(msg.foc_status.driver_enable_status)}


def move(arm, gripper, width_mm, force_n, timeout=8.):
    first = read_state(arm, gripper)
    time.sleep(.2)
    read_state(arm, gripper, first['joints'])
    gripper.move_gripper_m(value=width_mm / 1000, force=force_n)
    deadline = time.monotonic() + timeout
    stable = 0
    while time.monotonic() < deadline:
        time.sleep(.1)
        state = read_state(arm, gripper, first['joints'])
        stable = stable + 1 if state['enabled'] and abs(state['width_mm'] - width_mm) <= .5 else 0
        if stable >= 3:
            return state
    raise RuntimeError('Gripper did not reach target within timeout')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--width-mm', type=float, help='Explicit target 0..100 mm; omitted means read-only')
    parser.add_argument('--force-n', type=float, default=1., help='0.1..3 N; default 1 N')
    args = parser.parse_args()
    if args.width_mm is not None and (not math.isfinite(args.width_mm) or not 0 <= args.width_mm <= 100):
        parser.error('width must be finite and in 0..100 mm')
    if not math.isfinite(args.force_n) or not .1 <= args.force_n <= 3:
        parser.error('force must be finite and in 0.1..3 N')
    from check_workspace import check
    check()
    from pyAgxArm import AgxArmFactory, create_agx_arm_config, resolve_firmware_profile
    config = create_agx_arm_config(robot='nero', comm='can', channel='can0',
                                  firmeware_version=resolve_firmware_profile('nero', '1.20'))
    arm = AgxArmFactory.create_arm(config)
    gripper = arm.init_effector(arm.OPTIONS.EFFECTOR.AGX_GRIPPER)
    arm.connect()
    result = {'target_mm': args.width_mm, 'force_n': args.force_n}
    try:
        time.sleep(1.)
        result['state'] = (read_state(arm, gripper) if args.width_mm is None
                           else move(arm, gripper, args.width_mm, args.force_n))
        result['ok'] = True
        # Keep the commanded width after successful motion, for observation/use.
        print(json.dumps(result, ensure_ascii=False))
    except BaseException as exc:
        result.update(ok=False, error=str(exc))
        if args.width_mm is not None:
            gripper.disable_gripper()
        raise
    finally:
        arm.disconnect()
        log = Path(__file__).resolve().parents[1] / 'runtime-private/logs/gripper-direct.jsonl'
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a') as stream:
            stream.write(json.dumps({'time': time.time(), **result}) + '\n')


if __name__ == '__main__':
    main()
