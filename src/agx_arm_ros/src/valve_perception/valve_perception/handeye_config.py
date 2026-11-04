"""Read calibrated TF defaults without constructing ROS nodes."""
from pathlib import Path
import math
import yaml


def handeye_defaults(path=None):
    if path is None:
        from ament_index_python.packages import get_package_share_directory
        path = Path(get_package_share_directory('valve_perception')) / 'config/handeye_eye_in_hand.yaml'
    data = yaml.safe_load(Path(path).read_text())
    keys = ['x', 'y', 'z', 'qx', 'qy', 'qz', 'qw', 'frame_id', 'child_frame_id']
    if set(data) != set(keys) or not all(isinstance(data[k], str) and data[k] for k in keys):
        raise ValueError('handeye calibration must contain explicit string values')
    if not all(math.isfinite(float(data[k])) for k in keys[:7]):
        raise ValueError('handeye calibration must be finite')
    return {key: data[key] for key in keys}


def handeye_arguments(path=None):
    result = []
    for key, value in handeye_defaults(path).items():
        result.extend(['--' + key.replace('_', '-'), value])
    return result
