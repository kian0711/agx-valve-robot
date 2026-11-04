"""Read the saved Nero initial joint position without commanding motion."""
from agx_studio_common import paths as _paths

import json
import math
from pathlib import Path


INITIAL_POSE_PATH = _paths.autostart_path('initial_position.json')
JOINT_NAMES = tuple(f'joint{i}' for i in range(1, 8))


def load_initial_target(path=INITIAL_POSE_PATH, *, limits=None):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    angles = data.get('joint_rad')
    if (data.get('robot') != 'Nero' or data.get('note') != '初始位置'
            or data.get('joint_names') != list(JOINT_NAMES)
            or not isinstance(angles, list) or len(angles) != 7
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) for v in angles)):
        raise ValueError('初始位置记录无效或不完整')
    target = dict(zip(JOINT_NAMES, (float(v) for v in angles)))
    if limits is not None:
        from agx_arm_bridge.limit_recovery import RECOVERY_MARGIN
        for name, value in target.items():
            lo, hi = limits[name]
            if not lo <= value <= hi or hi-lo <= 2*RECOVERY_MARGIN:
                raise ValueError('初始位置超出关节限位或安全余量：'+name)
            target[name] = min(max(value, lo+RECOVERY_MARGIN), hi-RECOVERY_MARGIN)
    return target
