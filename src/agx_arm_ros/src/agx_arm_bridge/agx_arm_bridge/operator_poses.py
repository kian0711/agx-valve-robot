"""Operator home is the commissioned jog pose; transport stow stays separate."""
import json
import math
from pathlib import Path
from agx_studio_common import paths
from agx_arm_bridge.custom_poses import CustomPoses


def load_control_initial(*, limits, config_path=None, poses=None):
    config_path = config_path or paths.config_file('boot-home.json')
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    pose_id = config.get('startup_jog_pose_id')
    expected = config.get('startup_jog_target')
    if not pose_id or not isinstance(expected, dict) or set(expected) != set(limits):
        raise ValueError('初始准备位置未配置，需先核验开机准备姿态')
    _, _, target = (poses or CustomPoses()).get(pose_id, limits)
    if (set(target) != set(expected) or
            any(type(expected[k]) not in (int, float)
                or not math.isfinite(expected[k])
                or abs(expected[k] - target[k]) > 1e-6 for k in target)):
        raise ValueError('初始准备位置已变化，需重新核验；不会退回收纳位置')
    return dict(target)
