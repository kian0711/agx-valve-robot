#!/usr/bin/env python3
"""Cold-boot limit alignment before ROS acquires CAN; no navigation commands."""
import json
import sys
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


def main():
    config=json.loads(CONFIG.read_text())
    if not config.get('enabled'): return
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
    startup.run_arm(seed_limits=config['joint_limits'],prepare_planning=True,guard=guard,recover_boot_fault=True,
                    commissioned=commissioned_pose(config))
    print(f'COLD_BOOT_STAGE alignment_done elapsed_s={time.monotonic()-start:.3f}',flush=True)


if __name__=='__main__': main()
