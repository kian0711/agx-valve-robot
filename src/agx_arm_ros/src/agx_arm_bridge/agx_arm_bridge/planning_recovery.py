"""Short-lived diagnostic state shared by the planning bootstrap and Web UI."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.planning_recovery')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import json
import os
from pathlib import Path
import time

STATUS_PATH = Path('/tmp/agx_planning_seed_status.json')


def publish_status(phase, message, path=STATUS_PATH):
    temporary = path.with_name(path.name + f'.{os.getpid()}.tmp')
    try:
        temporary.write_text(json.dumps({'phase': phase, 'message': message,
                                        'updated_monotonic': time.monotonic()},
                                       ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, path)
    except OSError:
        _exception_logger.warning('planning_recovery.publish_status: exception handled (details omitted)')
        pass


def recovery_message(path=STATUS_PATH, now=None, default='等待按当前位置重新对齐控制器'):
    now = time.monotonic() if now is None else now
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        age = now - float(data['updated_monotonic'])
        if 0 <= age <= 6 and isinstance(data.get('message'), str):
            return data['message']
    except (OSError, ValueError, KeyError, TypeError):
        _safety_logger.error('planning_recovery.recovery_message: exception handled (details omitted)')
        pass
    return default
