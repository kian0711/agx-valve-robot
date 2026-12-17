"""Nero spin about the installed gripper's own +Z line, in the negative sense."""
from functools import lru_cache
import math
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation as R

from agx_arm_bridge import jaw_pivot
from agx_arm_bridge.base_x_lower import MAX_JOINT_SPEED_DEG_S

ACTION = 'relative_gripper_local_z_minus90'
NAME = '夹爪自转 · 自身 Z −90°'


@lru_cache(maxsize=1)
def mount(xml):
    """Return tcp_link -> gripper_base. Only accept the commissioned rigid mount."""
    if not xml:
        raise ValueError('夹爪安装模型未就绪')
    links = {j.find('child').get('link'): j for j in ET.fromstring(xml).findall('joint')}

    def fixed(parent, child):
        j = links.get(child)
        if j is None or j.get('type') != 'fixed' or j.find('parent').get('link') != parent:
            raise ValueError('夹爪安装模型不匹配，未执行运动')
        origin = j.find('origin')
        def vec(key):
            a = np.array([float(v) for v in origin.get(key, '0 0 0').split()])
            if a.shape != (3,) or not np.isfinite(a).all():
                raise ValueError('夹爪安装参数无效')
            return a
        return vec('xyz'), R.from_euler('xyz', vec('rpy'))

    tcp, rt = fixed('link7', 'tcp_link')
    flange, rf = fixed('link7', 'gripper_flange')
    spacer, rb = fixed('gripper_flange', 'gripper_base')
    p = rt.inv().apply(flange + rf.apply(spacer) - tcp)
    r = rt.inv() * rf * rb
    # Flat contact midpoint is 5 mm behind the tips of the 138 mm gripper.
    if (np.linalg.norm(p + r.apply([0., 0., .133]) - jaw_pivot.OFFSET_M) > .0001
            or np.linalg.norm(r.apply([0., 0., 1.]) - [1., 0., 0.]) > .0001):
        raise ValueError('夹爪安装方向或尺寸不匹配，未执行运动')
    return p, r


def target(position, quaternion, xml, *, speed_deg_s=MAX_JOINT_SPEED_DEG_S):
    from agx_arm_bridge.motion_speed import positive_speed
    speed_deg_s = positive_speed(speed_deg_s, '夹爪自转关节速度 °/s')
    offset, rotation = mount(xml)
    start = R.from_quat(quaternion)
    base = np.asarray(position) + start.apply(offset)
    if base.shape != (3,) or not np.isfinite(base).all():
        raise ValueError('夹爪位置反馈无效')
    poses = []
    for degrees in range(-2, -91, -2):
        # Right multiplication in gripper_base, then convert back to the planner TCP.
        tcp = start * rotation * R.from_euler('z', degrees, degrees=True) * rotation.inv()
        poses.append(dict(p=(base - tcp.apply(offset)).tolist(), q=tcp.as_quat().tolist()))
    return poses[-1], 90. / speed_deg_s, poses


def validate_path(trajectory, goal, xml):
    if len(trajectory.points) < 2:
        raise ValueError('夹爪自转轨迹不完整')
    offset, rotation = mount(xml)
    rot, pos = jaw_pivot._sample_fk(trajectory, xml)
    origins = pos + rot @ offset
    pads = pos + rot @ jaw_pivot.OFFSET_M
    drift = np.maximum(np.linalg.norm(origins - origins[0], axis=1),
                       np.linalg.norm(pads - pads[0], axis=1))
    bases = rot @ rotation.as_matrix()
    local = bases[0].T @ bases
    angles = np.arctan2(local[:, 1, 0], local[:, 0, 0])
    axis_error = R.from_matrix(R.from_euler('z', -angles).as_matrix() @ local).magnitude()
    tol = jaw_pivot.ANGLE_TOL
    if (not np.isfinite(drift + angles + axis_error).all()
            or drift.max() > jaw_pivot.MAX_DRIFT_M or axis_error.max() > tol):
        raise ValueError('夹爪自转偏移超过 2 mm 或轴偏差超过 0.5°')
    if (angles.max() > tol or angles.min() < -math.pi / 2 - tol
            or (angles - np.minimum.accumulate(angles)).max() > tol):
        raise ValueError('夹爪自转方向或进度异常')
    expected = R.from_euler('z', -90, degrees=True)
    end = R.from_matrix(rot[-1].copy())
    if ((expected.inv() * R.from_matrix(local[-1].copy())).magnitude() > tol
            or (end.inv() * R.from_quat(goal['q'])).magnitude() > tol
            or np.linalg.norm(pos[-1] - goal['p']) > jaw_pivot.MAX_DRIFT_M
            or np.linalg.norm(pads[-1] - jaw_pivot.center(goal['p'], goal['q'])) > jaw_pivot.MAX_DRIFT_M):
        raise ValueError('夹爪自转未到达自身 Z −90° 目标')
    return {'max_axis_drift_mm': round(float(drift.max()) * 1000, 3),
            'max_axis_error_deg': round(math.degrees(axis_error.max()), 3)}
