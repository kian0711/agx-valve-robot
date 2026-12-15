#!/usr/bin/env python3
"""Cold-boot limit alignment before ROS acquires CAN; no navigation commands."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import startup


ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / 'runtime-private/config/boot-home.json'


def commissioned_pose(config):
    if not config.get('startup_jog_pose_id'):
        return None
    # The same persisted operator pose and pinned angles used by BootHome.
    # No ROS node, enable or target may be created here.
    for package in ('agx_studio_common', 'agx_arm_bridge'):
        sys.path.insert(0, str(ROOT/'src/agx_arm_ros/src'/package))
    from agx_arm_bridge.operator_poses import load_control_initial
    pose = load_control_initial(limits=config['joint_limits'], config_path=CONFIG)
    if config.get('startup_jog_target') != pose:
        raise ValueError('开机准备位不一致，未使能')
    return [pose[f'joint{i}'] for i in range(1, 8)]


BOOT_ID = Path('/proc/sys/kernel/random/boot_id')


def verify_alignment(arm, target, limits, guard):
    """Only hand off a stable, in-bounds position with all CAN groups advancing."""
    from boot_health import DRIVER_FAULTS
    guard()
    names = ('joint_12', 'joint_34', 'joint_56', 'joint_7')
    for sample in range(6):
        if sample:
            time.sleep(.1)
        status = startup.fresh(arm.get_arm_status(), 'aligned status')
        if status.msg.arm_status != 0 or status.msg.ctrl_mode != 1:
            raise RuntimeError('arm left CAN control after alignment')
        q = list(startup.fresh(arm.get_joint_angles(), 'aligned joints').msg)
        if len(q) != 7 or not all(limits[f'joint{i}'][0] <= v <= limits[f'joint{i}'][1]
                                  for i, v in enumerate(q, 1)):
            raise RuntimeError('alignment feedback outside planning limits')
        if startup.joint_error_deg(q, target) > .1:
            raise RuntimeError('alignment target mismatch')
        stamps = [status.timestamp] + [getattr(arm._parser, n).timestamp for n in names]
        for i in range(1, 8):
            driver = startup.fresh(arm.get_driver_states(i), 'aligned driver')
            flags = driver.msg.foc_status
            if not flags.driver_enable_status or any(getattr(flags, f) for f in DRIVER_FAULTS):
                raise RuntimeError(f'J{i} driver not ready after alignment')
            stamps.append(driver.timestamp)
        now = time.time()
        if not all(0 <= now - stamp <= .25 for stamp in stamps):
            raise RuntimeError('stale feedback after alignment')
        if not sample:
            first, initial_stamps = q, stamps
        elif startup.joint_error_deg(q, first) > .05:
            raise RuntimeError('arm moving after alignment')
    if any(b - a < .4 for a, b in zip(initial_stamps, stamps)):
        raise RuntimeError('feedback not advancing after alignment')
    guard()
    return q


def record(boot_id, phase, message, **fields):
    state = CONFIG.with_name('boot-home-state.json')
    data = dict(boot_id=boot_id, phase=phase, message=message, updated_at=time.time(), **fields)
    with tempfile.NamedTemporaryFile('w', dir=state.parent, delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False, allow_nan=False)
    os.replace(tmp.name, state)


def main():
    config = json.loads(CONFIG.read_text())
    if not config.get('enabled'):
        return
    boot_id = BOOT_ID.read_text().strip()
    state = CONFIG.with_name('boot-home-state.json')
    if state.exists() and json.loads(state.read_text()).get('boot_id') == boot_id:
        raise RuntimeError('cold alignment already attempted this boot')
    # A killed or timed-out SDK service must never be taken as a successful return.
    def block(message):
        record(boot_id, 'failed', message, alignment_failed=True)
    block('开机退限尚未通过核验，自动回位未启动')
    try:
        aligned, at_ready = align(config)
    except startup.AlignmentEnvelopeExceeded:
        block('当前姿态超出已验证开机退限范围，未使能，请现场检查腕部和关节限位')
        raise
    except Exception:
        block('开机退限或停稳核验失败，已阻止自动回位，请检查底盘、急停和七轴反馈')
        raise
    record(boot_id, 'waiting', '开机限位已核验，等待规划回位', aligned_rad=aligned,
           verify_ready_only=at_ready)


def align(config):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2] / 'install/nav-sdk/lib/python3.10/site-packages'))
    from nav_sdk import NavClient
    nav=NavClient('http://192.168.123.100:8888/api/nav',timeout=4)
    def guard():
        result=nav.nav_state()
        if result.get('code') not in (0,200):raise RuntimeError('chassis state unavailable')
        state=result.get('data') or {};estop=state.get('estop') or {}
        if not estop.get('available') or estop.get('active') or (state.get('nav_serial') or {}).get('active'):
            raise RuntimeError('chassis moving or estop unavailable/active')
        task=nav.tasks_current_run()
        if task.get('code') not in (0,200) or (task.get('data') or {}).get('active'):
            raise RuntimeError('chassis task still active')
    start = time.monotonic()
    # Complete the guarded startup alignment before ROS takes CAN ownership.
    nav.timeout = 2
    deadline = start + 120
    while True:
        try:
            nav.login(config['username'], config['password'])
            guard()
            break
        except Exception as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError('chassis boot readiness timeout; alignment not performed') from exc
            print(f'COLD_BOOT_STAGE waiting_chassis elapsed_s={time.monotonic()-start:.3f} reason={type(exc).__name__}', flush=True)
            time.sleep(1)
    nav.timeout = 4
    print(f'COLD_BOOT_STAGE chassis_ready elapsed_s={time.monotonic()-start:.3f}',flush=True)
    commissioned = commissioned_pose(config)

    def verify(arm, target):
        return verify_alignment(arm, target, config['joint_limits'], guard)
    aligned = startup.run_arm(seed_limits=config['joint_limits'], prepare_planning=True,
                              guard=guard, recover_boot_fault=True,
                              commissioned=commissioned, verify_alignment=verify)
    print(f'COLD_BOOT_STAGE alignment_done elapsed_s={time.monotonic()-start:.3f}',flush=True)
    return aligned, commissioned is not None and startup.joint_error_deg(aligned, commissioned) <= .1


if __name__=='__main__': main()
