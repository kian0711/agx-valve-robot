"""Persist feedback-loss acknowledgement without issuing hardware commands."""
import json
import os
from pathlib import Path
import tempfile
import time
from agx_studio_common import paths

FAULT = paths.config_file('arm-feedback-loss.json')
BOOT = Path('/proc/sys/kernel/random/boot_id')


def feedback_recovery_required(path=FAULT, boot=BOOT):
    if not path.exists():
        return False
    try:
        state = json.loads(path.read_text())
        if (not isinstance(state, dict) or
                not isinstance(state.get('boot_id'), str) or not state['boot_id'] or
                type(state.get('latched')) is not bool):
            return True
        return state['boot_id'] == boot.read_text().strip() and state['latched']
    except (OSError, ValueError, AttributeError):
        return True


def record_feedback_loss(latched, path=FAULT, boot=BOOT):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name+'.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump({'latched': bool(latched), 'boot_id': boot.read_text().strip(),
                       'time': time.time(),
                       'reason': '通信曾中断，请核验位置后人工恢复使能' if latched else ''}, stream)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
