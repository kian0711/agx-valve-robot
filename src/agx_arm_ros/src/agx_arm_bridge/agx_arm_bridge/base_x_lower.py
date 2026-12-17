"""Explicit base-X -90 degree rotation combined with base-Z -60 mm travel."""
import math

ACTION = 'relative_base_x_minus90_z_minus60'
NAME = '基座 X −90° / Z −60 mm'
MAX_JOINT_SPEED_DEG_S = 4.


def target(position, quaternion):
    # Reuse the fixed-base quaternion convention; never rotate about tool X.
    from agx_arm_bridge.relative_shortcuts import shortcut_target
    _, _, waypoints = shortcut_target(position, quaternion, 'relative_base_x_minus90')
    for i, waypoint in enumerate(waypoints):
        waypoint['p'][2] -= .06 * (i + 1) / len(waypoints)
    return waypoints[-1], 90. / MAX_JOINT_SPEED_DEG_S, waypoints


def validate_path(trajectory, target_pose, model_xml):
    import numpy as np
    from scipy.spatial.transform import Rotation
    from agx_arm_bridge.xyz_path_geometry import tcp_fk
    if not model_xml or len(trajectory.points) < 2:
        raise ValueError('组合旋转轨迹或模型不完整')
    names, points = trajectory.joint_names, trajectory.points
    first = tcp_fk(dict(zip(names, points[0].positions)), model_xml)
    offset = np.array([0., 0., -.06])
    previous = max_position = max_axis = 0.
    for a, b in zip(points, points[1:]):
        count = max(5, math.ceil(max(abs(y-x) for x,y in zip(a.positions,b.positions))/math.radians(1)))
        for fraction in np.linspace(0., 1., count+1):
            matrix = tcp_fk(dict(zip(names, [x+(y-x)*fraction for x,y in zip(a.positions,b.positions)])), model_xml)
            relative = matrix[:3,:3] @ first[:3,:3].T
            angle = math.atan2(relative[2,1], relative[1,1])
            progress = -angle
            axis = float(Rotation.from_matrix(Rotation.from_rotvec([angle,0.,0.]).as_matrix().T @ relative).magnitude())
            position = float(np.linalg.norm(matrix[:3,3]-first[:3,3]-offset*progress/(math.pi/2)))
            if not math.isfinite(axis+position+progress) or axis > math.radians(.5) or position > .002:
                raise ValueError('基座 X −90° / Z −60 mm 路径偏差超过 2 mm / 0.5°')
            if progress < -math.radians(.5) or progress > math.radians(90.5) or progress < previous-math.radians(.5):
                raise ValueError('组合旋转方向或进度异常')
            previous = progress
            max_position, max_axis = max(max_position,position), max(max_axis,axis)
    final = tcp_fk(dict(zip(names, points[-1].positions)), model_xml)
    expected = Rotation.from_rotvec([-math.pi/2,0.,0.]).as_matrix() @ first[:3,:3]
    final_axis = Rotation.from_matrix(expected.T @ final[:3,:3]).magnitude()
    target_axis = Rotation.from_matrix(expected.T @ Rotation.from_quat(target_pose['q']).as_matrix()).magnitude()
    if (abs(previous-math.pi/2) > math.radians(.5) or final_axis > math.radians(.5)
            or target_axis > math.radians(.5)
            or np.linalg.norm(final[:3,3]-first[:3,3]-offset) > .002
            or np.linalg.norm(np.array(target_pose['p'])-first[:3,3]-offset) > .002):
        raise ValueError('组合旋转未达到完整 −90° / −60 mm 目标')
    return {'max_path_error_mm':round(max_position*1000,3),
            'max_axis_error_deg':round(math.degrees(max_axis),3)}


def retime(trajectory, actual, limits, model_limits, *, speed_deg_s=MAX_JOINT_SPEED_DEG_S):
    from agx_arm_bridge.saved_pose import validate_path as validate_joint_path
    target_joints = dict(zip(trajectory.joint_names, trajectory.points[-1].positions))
    _, seconds, scale = validate_joint_path(trajectory, target_joints, actual, limits,
                                           speed_deg_s, model_limits)
    for point in trajectory.points:
        ns = round((point.time_from_start.sec+point.time_from_start.nanosec/1e9)*scale*1e9)
        point.time_from_start.sec, point.time_from_start.nanosec = divmod(ns, 1000000000)
        point.velocities = [v/scale for v in point.velocities]
        point.accelerations = [a/scale**2 for a in point.accelerations]
    return seconds*scale
