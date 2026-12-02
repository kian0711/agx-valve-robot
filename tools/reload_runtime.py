#!/usr/bin/env python3
"""Guarded web/vision reload. Never sends enable, home or motion commands."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path('/home/dog/agx_arm')
sys.path.insert(0, str(ROOT / 'deploy'))
from arm_control_modules import idle_snapshot, protected_pids, web_environment, read_json, check_idle
from arm_driver_maintenance import DriverMaintenanceHold
from project_entry import assert_lease
from runtime_audit import inventory

SERVICES = {'web': 'agx-web.service', 'vision': 'agx-valve-detector.service'}


def measured(status):
    t = status.get('telemetry', {})
    if t.get('fresh') is not True or t.get('error') != 0 or t.get('arm_status') != 0:
        raise ValueError('Fresh fault-free arm feedback is required')
    g = t.get('gripper', {})
    if g.get('busy') is True or g.get('fault') is True:
        raise ValueError('Gripper is busy or faulted')
    return {key: t.get('joints', {}).get(key) for key in ('joint'+str(i) for i in range(1, 8))}


def reload(services):
    assert_lease()
    subprocess.run(['python3', str(ROOT / 'tools/check_workspace.py')], check=True, cwd=ROOT)
    _, drift = inventory()
    if drift:
        raise ValueError('Install all reviewed runtime dependencies before reload: ' + '; '.join(drift))
    environment = web_environment()
    config = Path(environment.get('AGX_STUDIO_CONFIG_DIR', str(ROOT / 'runtime-private/config')))
    before = idle_snapshot(config)
    joints = measured(before['arm'])
    pids = protected_pids()
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    hold = DriverMaintenanceHold(config, boot)
    hold.begin(joints, preserve_stale=True)
    # Failures deliberately retain the hold; never recover by sending a home command.
    try:
        time.sleep(.3)
        idle_snapshot(config)
        for service in services:
            subprocess.run(['systemctl', '--user', 'restart', SERVICES[service]], check=True, timeout=40)
        deadline = time.monotonic() + 30
        while True:
            try:
                after = idle_snapshot(config)
                current = measured(after['arm'])
                break
            except (OSError, ValueError, RuntimeError):
                if time.monotonic() >= deadline:
                    raise RuntimeError('Reload did not regain idle feedback; maintenance pause retained')
                time.sleep(.5)
        if protected_pids() != pids:
            raise RuntimeError('A protected motion service changed; maintenance pause retained')
        hold.finish(current, Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                    fresh=True, error=0, idle=True)
    except BaseException:
        print('Reload failed: same-boot automatic homing remains paused. Inspect before recovery.', file=sys.stderr)
        raise
    return {'reloaded': services, 'motion_services_unchanged': True,
            'max_joint_change_rad': max(abs(current[k]-joints[k]) for k in joints),
            'automatic_home_command_sent': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('services', choices=tuple(SERVICES), nargs='+')
    args = p.parse_args()
    print(json.dumps(reload(list(dict.fromkeys(args.services))), indent=2))


if __name__ == '__main__':
    main()
