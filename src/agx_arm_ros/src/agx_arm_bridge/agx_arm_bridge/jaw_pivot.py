"""Nero 100 mm fingers, fixed pad midpoint, rotation about the base X direction."""
import math

import numpy as np
from scipy.spatial.transform import Rotation

ACTION = 'relative_base_x_minus90_jaw_center'
NAME = '夹指中心 · 基座 X −90°'
# tcp_link = link7. Flange (31, 0, -23.5) mm, spacer 6 mm, fingers
# 138 mm, flat contact faces extend 10 mm back from the tips. The two
# fingers translate symmetrically so the midpoint is independent of gap.
OFFSET_M = (.170, 0., -.0235)
MAX_DRIFT_M = .002
ANGLE_TOL = math.radians(.5)


def center(position, quaternion):
    return np.asarray(position) + Rotation.from_quat(quaternion).apply(OFFSET_M)


def target(position, quaternion):
    from agx_arm_bridge.relative_shortcuts import shortcut_target
    from agx_arm_bridge.base_x_lower import MAX_JOINT_SPEED_DEG_S
    _, _, waypoints = shortcut_target(position, quaternion, 'relative_base_x_minus90')
    pivot = center(position, quaternion)
    for pose in waypoints:
        pose['p'] = (pivot - Rotation.from_quat(pose['q']).apply(OFFSET_M)).tolist()
    return waypoints[-1], 90. / MAX_JOINT_SPEED_DEG_S, waypoints


def center_error(position, quaternion, goal):
    return float(np.linalg.norm(center(position, quaternion) - center(goal['p'], goal['q'])))


def _sample_fk(trajectory, model_xml):
    """Batch the same linear joint interpolation as the TCP audit within the heartbeat."""
    from agx_arm_bridge.xyz_path_geometry import tcp_chain
    joints = np.array([p.positions for p in trajectory.points], dtype=float)
    if (joints.shape != (len(trajectory.points), len(trajectory.joint_names))
            or not np.isfinite(joints).all()):
        raise ValueError('夹指旋转轨迹关节数据无效')
    delta = np.diff(joints, axis=0)
    steps = np.maximum(5, np.ceil(np.max(abs(delta), axis=1) / math.radians(1))).astype(int)
    row = np.repeat(np.arange(len(delta)), steps)
    fraction = (np.arange(len(row)) - (steps.cumsum() - steps)[row]) / steps[row]
    samples = np.vstack((joints[row] + delta[row] * fraction[:, None], joints[-1]))
    values = dict(zip(trajectory.joint_names, samples.T))
    rot, pos = np.eye(3), np.zeros(3)
    for name, kind, xyz, rpy, axis in tcp_chain(model_xml):
        pos = pos + rot @ xyz
        rot = rot @ Rotation.from_euler('xyz', rpy).as_matrix()
        if kind in ('revolute', 'continuous'):
            unit = np.asarray(axis) / np.linalg.norm(axis)
            rot = rot @ Rotation.from_rotvec(values[name][:, None] * unit).as_matrix()
        elif kind == 'prismatic':
            pos = pos + (rot @ axis) * values[name][:, None]
        elif kind != 'fixed':
            raise ValueError('不支持的 TCP 模型关节')
    return np.broadcast_to(rot, (len(samples), 3, 3)), np.broadcast_to(pos, (len(samples), 3))


def check_joint_clearance(trajectory, limits):
    # A point at the hard stop can be accepted by IK but trigger an automatic
    # retreat on the next command. Reject it before moving the grasp point.
    from agx_arm_bridge.limit_recovery import TRIGGER_MARGIN
    for point in trajectory.points:
        for name, q in zip(trajectory.joint_names, point.positions):
            lo, hi = limits[name]
            if not lo + TRIGGER_MARGIN <= q <= hi - TRIGGER_MARGIN:
                raise ValueError(f'夹指中心旋转路径接近 {name} 限位，未执行运动')


def validate_path(trajectory, goal, model_xml):
    if not model_xml or len(trajectory.points) < 2:
        raise ValueError('夹指旋转轨迹或模型不完整')
    rot, pos = _sample_fk(trajectory, model_xml)
    centers = pos + rot @ OFFSET_M
    pivot = center(goal['p'], goal['q'])
    drift = np.maximum(np.linalg.norm(centers - centers[0], axis=1),
                       np.linalg.norm(centers - pivot, axis=1))
    relative = rot @ rot[0].T
    angle = np.arctan2(relative[:, 2, 1], relative[:, 1, 1])
    axis = Rotation.from_matrix(Rotation.from_euler('x', -angle).as_matrix() @ relative).magnitude()
    if not np.isfinite(drift + angle + axis).all() or drift.max() > MAX_DRIFT_M or axis.max() > ANGLE_TOL:
        raise ValueError('夹指中心偏移超过 2 mm 或旋转轴偏差超过 0.5°')
    if (angle.max() > ANGLE_TOL or angle.min() < -math.pi/2 - ANGLE_TOL
            or (angle - np.minimum.accumulate(angle)).max() > ANGLE_TOL):
        raise ValueError('夹指旋转方向或进度异常')
    expected = Rotation.from_euler('x', -math.pi/2) * Rotation.from_matrix(rot[0].copy())
    actual = Rotation.from_matrix(rot[-1].copy())
    wanted = Rotation.from_quat(goal['q'])
    if (max((expected.inv()*actual).magnitude(), (expected.inv()*wanted).magnitude(),
            (wanted.inv()*actual).magnitude()) > ANGLE_TOL
            or np.linalg.norm(pos[-1] - goal['p']) > MAX_DRIFT_M):
        raise ValueError('夹指旋转未到达基座 X −90° 目标')
    return {'max_jaw_drift_mm': round(float(drift.max()) * 1000, 3),
            'max_axis_error_deg': round(math.degrees(axis.max()), 3)}
