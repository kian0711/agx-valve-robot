"""Read-only, credential-free overview. No subprocesses or device commands."""
import json
import os
from pathlib import Path

BASELINE = Path('/home/dog/agx_arm/runtime-private/release/current.json')


def runtime_health(arm, preview):
    t = arm.get('telemetry', {})
    g = t.get('gripper', {})
    mem = {line.split(':')[0]: int(line.split()[1])
           for line in Path('/proc/meminfo').read_text().splitlines()}
    fingerprint = None
    try:
        value = json.loads(BASELINE.read_text()).get('fingerprint', '')
        if len(value) == 64 and all(c in '0123456789abcdef' for c in value):
            fingerprint = value[:12]
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return {'feedback_fresh': t.get('fresh') is True, 'arm_fault': t.get('error'),
            'boot_ready': arm.get('boot_home', {}).get('ready') is True,
            'gripper_fresh': g.get('fresh') is True, 'gripper_width_mm': g.get('width_mm'),
            'available_mb': round(mem['MemAvailable'] / 1024),
            'load_1m': round(os.getloadavg()[0], 2), 'preview': preview,
            'recorded_fingerprint': fingerprint}
