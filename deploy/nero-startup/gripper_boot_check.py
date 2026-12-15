#!/usr/bin/env python3
"""Verify the gripper independently. No motion, enable or calibration."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / 'runtime-private/config/gripper-boot-state.json'


def save(phase, message, **details):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    data = {'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            'phase': phase, 'message': message, 'updated_at': time.time(), **details}
    temporary = STATE.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    os.chmod(temporary, 0o600)
    temporary.replace(STATE)
    print(json.dumps(data, ensure_ascii=False), flush=True)


def can_ready():
    channel = Path('/sys/class/net/can0')
    try:
        return (bool(int((channel / 'flags').read_text(), 16) & 1)
                and int((channel / 'statistics/rx_packets').read_text()) > 0)
    except (OSError, ValueError):
        return False


def verify_drive(grip, decode):
    """Controller parameter replies and 0x2A8 heartbeats alone are not proof of power."""
    last_stamp = None
    enabled_samples = 0
    all_zero = True
    for _ in range(12):
        time.sleep(.15)
        raw = grip.get_gripper_status()
        stamp = getattr(raw, 'timestamp', None)
        if (type(stamp) not in (float, int) or not 0 <= time.time() - stamp < .25
                or (last_stamp is not None and stamp <= last_stamp)):
            raise RuntimeError('夹爪反馈过期或时间戳未更新')
        state = decode(raw)
        last_stamp = stamp
        if not all(math.isfinite(state[k]) for k in ('width_mm', 'force_n')):
            raise RuntimeError('夹爪开度或力度反馈无效')
        enabled_samples = enabled_samples + 1 if state['enabled'] else 0
        all_zero = all_zero and not state['enabled'] and state['width_mm'] == state['force_n'] == 0
        if enabled_samples >= 3:
            return 'ready', '夹爪已使能，反馈与 100 mm 配置通过', state
    if all_zero:
        return ('unconfirmed', '夹爪未使能且反馈持续全零，无法确认在线。请检查指示灯、末端供电和连接线',
                state)
    return 'standby', '100 mm 配置已确认，夹爪未连续确认使能。请在安全条件下由操作员核验', state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=float, default=240.)
    args = parser.parse_args()
    if not 0 < args.timeout <= 300:
        parser.error('timeout must be in (0, 300] seconds')
    save('waiting', '等待夹爪 CAN 反馈')
    arm = None
    try:
        deadline = time.monotonic() + args.timeout
        while not can_ready():
            if time.monotonic() >= deadline:
                raise RuntimeError('夹爪 CAN 接口未就绪')
            time.sleep(.5)
        sys.path.insert(0, str(ROOT / 'tools'))
        from gripper_control import gripper_sample
        from pyAgxArm import AgxArmFactory, create_agx_arm_config, resolve_firmware_profile
        arm = AgxArmFactory.create_arm(create_agx_arm_config(
            robot='nero', comm='can', channel='can0',
            firmeware_version=resolve_firmware_profile('nero', '1.20')))
        grip = arm.init_effector(arm.OPTIONS.EFFECTOR.AGX_GRIPPER)
        arm.connect()
        time.sleep(1.)
        # Passive until the gripper channel itself is streaming. A query reads
        # only the range parameter, never requests enable or changes mode.
        while True:
            raw = grip.get_gripper_status()
            if (raw is not None and raw.hz >= 10 and 0 <= time.time()-raw.timestamp < .25):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError('没有新鲜的夹爪反馈')
            time.sleep(.2)
        config = grip.get_gripper_teaching_pendant_param(timeout=2)
        if config is None or not math.isclose(config.msg.max_range_config, .1, abs_tol=1e-6):
            raise RuntimeError('100 mm gripper configuration not confirmed')
        phase, message, state = verify_drive(grip, gripper_sample)
        save(phase, message, width_mm=state['width_mm'], enabled=state['enabled'],
             config_mm=100, check_only=True, zero_modified=False, motion_sent=False)
    except Exception as error:
        save('failed', str(error), zero_modified=False, motion_sent=False)
        raise
    finally:
        if arm is not None:
            arm.disconnect()


if __name__ == '__main__':
    main()
