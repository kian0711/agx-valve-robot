#!/usr/bin/env python3
"""After guarded full homing, verify the gripper without enabling or moving it."""
import argparse
import json
import math
import os
from pathlib import Path
import sys
import time
import urllib.request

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


def home_ready(snapshot):
    gate = snapshot.get('boot_home') or {}
    if gate.get('phase') in ('failed', 'disabled'):
        raise RuntimeError('guarded boot homing has not succeeded: ' + str(gate.get('message', '')))
    telemetry = snapshot.get('telemetry') or {}
    return bool(gate.get('ready') and snapshot.get('execution_ready')
                and telemetry.get('fresh') and telemetry.get('arm_status') == 0)


def verify_drive(arm, grip, read_state, joints):
    """Controller parameter replies and 0x2A8 heartbeats alone are not proof of power."""
    last_stamp = None
    enabled_samples = 0
    all_zero = True
    for _ in range(12):
        time.sleep(.15)
        state = read_state(arm, grip, joints)
        raw = grip.get_gripper_status()
        stamp = getattr(raw, 'timestamp', None)
        if (type(stamp) not in (float, int) or not 0 <= time.time() - stamp < .25
                or (last_stamp is not None and stamp <= last_stamp)):
            raise RuntimeError('夹爪反馈过期或时间戳未更新')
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
    save('waiting', '等待本次开机完整回位和控制就绪')
    arm = None
    try:
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status', timeout=3) as response:
                    snapshot = json.load(response)
            except (OSError, ValueError):
                time.sleep(1)
                continue
            if home_ready(snapshot):
                break
            time.sleep(1)
        else:
            raise RuntimeError('timed out waiting for full homing/control readiness')
        sys.path.insert(0, str(ROOT / 'tools'))
        from gripper_control import read_state
        from pyAgxArm import AgxArmFactory, create_agx_arm_config, resolve_firmware_profile
        arm = AgxArmFactory.create_arm(create_agx_arm_config(
            robot='nero', comm='can', channel='can0',
            firmeware_version=resolve_firmware_profile('nero', '1.20')))
        grip = arm.init_effector(arm.OPTIONS.EFFECTOR.AGX_GRIPPER)
        arm.connect()
        time.sleep(1.)
        first = read_state(arm, grip)
        config = grip.get_gripper_teaching_pendant_param(timeout=2)
        if config is None or not math.isclose(config.msg.max_range_config, .1, abs_tol=1e-6):
            raise RuntimeError('100 mm gripper configuration not confirmed')
        phase, message, state = verify_drive(arm, grip, read_state, first['joints'])
        with urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status', timeout=3) as response:
            latest = json.load(response)
        if not home_ready(latest):
            raise RuntimeError('夹爪复核期间整臂状态发生变化')
        web_grip = latest['telemetry'].get('gripper') or {}
        if (not web_grip.get('fresh') or web_grip.get('fault') or web_grip.get('stall_protected')
                or web_grip.get('enabled') is not state['enabled']):
            raise RuntimeError('网页与驱动的夹爪反馈不一致或有故障')
        save(phase, message, width_mm=state['width_mm'], enabled=state['enabled'],
             config_mm=100, zero_modified=False, motion_sent=False)
    except Exception as error:
        save('failed', str(error), zero_modified=False, motion_sent=False)
        raise
    finally:
        if arm is not None:
            arm.disconnect()


if __name__ == '__main__':
    main()
