"""Refine a complete Nero jaw rotation without changing its Cartesian goal."""
from concurrent.futures import Future
import math
import time
from types import SimpleNamespace

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation as R

from agx_arm_bridge import jaw_pivot
from agx_arm_bridge.limit_recovery import TRIGGER_MARGIN, RECOVERY_MARGIN
from agx_arm_bridge.xyz_path_geometry import tcp_chain
from agx_arm_bridge.xyz_move import validate_xyz_joint_path


def _kinematics(q, names, chain):
    n = len(q)
    pos = np.zeros((n, 3))
    rot = np.tile(np.eye(3), (n, 1, 1))
    axes, pivots = np.empty((n, 7, 3)), np.empty((n, 7, 3))
    for joint, kind, xyz, rpy, axis in chain:
        pos += rot @ xyz
        rot = rot @ R.from_euler('xyz', rpy).as_matrix()
        if kind == 'fixed':
            continue
        i = names.index(joint)
        unit = np.array(axis) / np.linalg.norm(axis)
        axes[:, i] = rot @ unit
        pivots[:, i] = pos
        rot = rot @ R.from_rotvec(q[:, i, None] * unit).as_matrix()
    jac = np.concatenate((np.cross(axes, pos[:, None] - pivots), axes), axis=2)
    return pos, rot, jac.transpose(0, 2, 1)


def _solve(seed, names, chain, positions, orientations, free_index, wanted):
    """Solve six TCP constraints plus a seventh joint coordinate in batches."""
    q = seed.copy()
    constraint = np.broadcast_to(np.eye(7)[free_index], (len(q), 1, 7))
    for _ in range(10):
        pos, rot, jac = _kinematics(q, names, chain)
        error = R.from_matrix(orientations @ rot.transpose(0, 2, 1)).as_rotvec()
        residual = np.column_stack((positions - pos, error, wanted - q[:, free_index]))
        if np.max(np.abs(residual)) < 1e-8:
            return q
        matrix = np.concatenate((jac, constraint), axis=1)
        step = np.linalg.solve(matrix, residual[..., None])[..., 0]
        q += np.clip(step, -.45, .45)
    raise ValueError('joint6 限位附近未找到连续逆解，未执行运动')


def _redistribute(q, names, model, wrist_end):
    chain = tcp_chain(model)
    moving = [(n, k) for n, k, *_ in chain if k != 'fixed']
    if len(moving) != 7 or set(moving) != {(n, 'revolute') for n in names}:
        raise ValueError('夹指旋转模型不匹配')
    p, r, _ = _kinematics(q, names, chain)
    relative = r @ r[0].T
    progress = -np.arctan2(relative[:, 2, 1], relative[:, 1, 1]) * 2 / np.pi
    if np.any(np.diff(progress) < -1e-6):
        raise ValueError('夹指旋转方向或进度异常')
    # First solve the full endpoint at a safe wrist angle. Then distribute
    # base yaw over the whole turn instead of adjusting the wrist at the stop.
    t = np.linspace(0., 1., 61)
    rot = R.from_euler('x', -np.pi/2 * t).as_matrix() @ r[0]
    pos = p[0] + r[0] @ jaw_pivot.OFFSET_M - rot @ jaw_pivot.OFFSET_M
    end = _solve(q[-1:], names, chain, pos[-1:], rot[-1:],
                 names.index('joint6'), np.array([wrist_end]))[0]
    seed = np.column_stack([np.interp(t, np.maximum.accumulate(progress), col) for col in q.T])
    yaw = names.index('joint1')
    wanted = q[0, yaw] + (end[yaw] - q[0, yaw]) * t
    adjusted = _solve(seed, names, chain, pos, rot, yaw, wanted)
    if np.max(abs(adjusted - seed)) > math.radians(35):
        raise ValueError('joint6 限位附近逆解分支偏移过大，未执行运动')
    adjusted[0] = q[0]
    return adjusted


def candidate(trajectory, goal, model, limits):
    """Return new points and dense collision samples only for a J6 boundary."""
    from trajectory_msgs.msg import JointTrajectoryPoint
    names = list(trajectory.joint_names)
    validate_xyz_joint_path(trajectory, limits, enforce_sample_jump=False)
    q = np.array([point.positions for point in trajectory.points])
    lo, hi = limits['joint6']
    wrist = q[:, names.index('joint6')]
    if np.all((lo + TRIGGER_MARGIN <= wrist) & (wrist <= hi - TRIGGER_MARGIN)):
        return None
    jaw_pivot.validate_path(trajectory, goal, model)
    if lo + TRIGGER_MARGIN <= wrist[-1] <= hi - TRIGGER_MARGIN:
        jaw_pivot.check_joint_clearance(trajectory, limits)
    bound = hi - RECOVERY_MARGIN if wrist[-1] > hi - TRIGGER_MARGIN else lo + RECOVERY_MARGIN
    try:
        path = _redistribute(q, names, model, bound)
    except np.linalg.LinAlgError as exc:
        raise ValueError('joint6 限位附近逆解奇异，未执行运动') from exc
    times = np.arange(len(path), dtype=float)
    times[0] -= .5
    times[-1] += .5
    times -= times[0]
    spline = CubicSpline(times, path, bc_type='clamped')
    points = []
    for stamp, angles, speed in zip(times, path, spline(times, 1)):
        point = JointTrajectoryPoint(positions=angles.tolist(), velocities=speed.tolist())
        ns = round(stamp * 1e9)
        point.time_from_start.sec, point.time_from_start.nanosec = divmod(ns, 1000000000)
        points.append(point)
    refined = SimpleNamespace(joint_names=names, points=points)
    validate_xyz_joint_path(refined, limits)
    jaw_pivot.check_joint_clearance(refined, limits)
    jaw_pivot.validate_path(refined, goal, model)
    # Position + velocity points select cubic interpolation. A uniform
    # retime scales derivatives inversely, preserving this same curve.
    samples = spline(np.interp(np.linspace(0., len(path)-1, 12*(len(path)-1)+1),
                               np.arange(len(path)), times))
    if np.max(abs(np.diff(samples, axis=0))) > math.radians(.5):
        raise ValueError('夹指旋转插值跳变，未执行运动')
    dense = SimpleNamespace(joint_names=names, points=[SimpleNamespace(positions=row) for row in samples])
    jaw_pivot.check_joint_clearance(dense, limits)
    report = jaw_pivot.validate_path(dense, goal, model)
    return points, samples, report


def refine(arm, future, seq, goal, generation, limits):
    """Only hand off a replacement after MoveIt validates every sampled state."""
    from moveit_msgs.srv import GetStateValidity
    from agx_arm_bridge.cartesian_diagnostics import checked_fraction

    def current():
        return (arm.operation_generation == generation and arm.busy == 'planning'
                and arm.xyz_active and arm.xyz_seq == seq
                and arm.xyz_operation.get('shortcut') == jaw_pivot.ACTION)

    if not current():
        return
    timer = None
    pending = set()
    finished = False
    deadline = time.monotonic() + 12.

    def finish(error=None):
        nonlocal finished
        if finished:
            return
        finished = True
        if timer is not None:
            arm.destroy_timer(timer)
        for f in list(pending):
            f.cancel()
        if not current():
            return
        response = future
        if error is not None:
            response = Future()
            response.set_exception(error)
        arm._plan_result(response, seq, goal, generation)

    def watch():
        if finished:
            return False
        if not current() or arm.sequence_cancelled(arm.xyz_client, seq):
            finish(ValueError('夹指旋转已取消，未执行运动'))
        elif time.monotonic() - arm.xyz_heartbeat_at > 1.5:
            finish(ValueError('旋转控制心跳中断，未执行运动'))
        elif time.monotonic() > deadline:
            finish(ValueError('旋转碰撞检查超时，未执行运动'))
        return not finished

    def submit():
        if finished:
            return
        req = GetStateValidity.Request()
        req.robot_state.is_diff = True
        req.robot_state.joint_state.name = list(trajectory.joint_names)
        req.robot_state.joint_state.position = next(rows).tolist()
        f = arm.jaw_validity.call_async(req)
        pending.add(f)
        f.add_done_callback(checked)

    def checked(done):
        nonlocal remaining
        if not watch():
            return
        pending.discard(done)
        try:
            verdict = done.result()
            if not verdict.valid:
                reason = '旋转路径存在碰撞' if verdict.contacts else '旋转路径状态检查未通过'
                finish(ValueError(reason + '，未执行运动'))
                return
            if remaining:
                remaining -= 1
                submit()
            elif not pending:
                trajectory.points = points
                arm.xyz_operation['jaw_refinement'] = dict(report, collision_samples=len(samples))
                finish()
        except Exception:
            if finished:
                raise
            finish(ValueError('旋转碰撞检查服务异常，未执行运动'))

    try:
        result = future.result()
        if checked_fraction(result.fraction) < .999999 or result.error_code.val != 1:
            return finish()
        trajectory = result.solution.joint_trajectory
        choice = candidate(trajectory, goal, arm._planning_urdf, limits)
        if choice is None:
            return finish()
        points, samples, report = choice
        if not watch():
            return
        if not arm.jaw_validity.service_is_ready():
            raise ValueError('旋转碰撞检查服务未就绪，未执行运动')
        arm.xyz_operation['message'] = '正在核验避开第六关节限位的夹指旋转路径'
        rows = iter(samples)
        remaining = len(samples) - 6
        timer = arm.create_timer(.2, watch)
        for _ in range(6):
            submit()
    except Exception as exc:
        if finished:
            raise
        finish(exc)
