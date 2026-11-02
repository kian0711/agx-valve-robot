#!/usr/bin/env python3
"""Cold-boot limit alignment before ROS acquires CAN; no navigation commands."""
import json
import sys
import time
from pathlib import Path

import startup


def main():
    config=json.loads(Path('/home/dog/.config/agx-studio/boot-home.json').read_text())
    if not config.get('enabled'): return
    sys.path.insert(0,'/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk')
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
    start=time.monotonic(); deadline=start+120
    while True:
        try:
            nav.login(config['username'],config['password']);guard();break
        except Exception:
            if time.monotonic()>=deadline:raise RuntimeError('chassis boot readiness timeout')
            time.sleep(1)
    print(f'COLD_BOOT_STAGE chassis_ready elapsed_s={time.monotonic()-start:.3f}',flush=True)
    startup.run_arm(seed_limits=config['joint_limits'],prepare_planning=True,guard=guard)
    print(f'COLD_BOOT_STAGE alignment_done elapsed_s={time.monotonic()-start:.3f}',flush=True)


if __name__=='__main__': main()
