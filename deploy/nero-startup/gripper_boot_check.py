#!/usr/bin/env python3
"""After guarded full homing, verify the gripper without enabling or moving it."""
import argparse
import json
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
        time.sleep(.3)
        state = read_state(arm, grip, first['joints'])
        config = grip.get_gripper_teaching_pendant_param(timeout=2)
        if config is None or abs(config.msg.max_range_config - .1) > 1e-6:
            raise RuntimeError('100 mm gripper configuration not confirmed')
        save('ready', '夹爪反馈与100 mm配置通过，可使用 tools/gripper_control.py',
             width_mm=state['width_mm'], zero_modified=False, motion_sent=False)
    except Exception as error:
        save('failed', str(error), zero_modified=False, motion_sent=False)
        raise
    finally:
        if arm is not None:
            arm.disconnect()


if __name__ == '__main__':
    main()
