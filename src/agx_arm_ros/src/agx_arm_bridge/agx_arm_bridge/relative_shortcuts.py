"""Fixed relative TCP actions in base_link; no hardware side effects on import."""
import math
import time

from agx_arm_bridge.base_x_lower import ACTION as BASE_X_LOWER, NAME as BASE_X_LOWER_NAME

from agx_arm_bridge import gripper_local_z, jaw_pivot

FIXED_WRIST_X = 'relative_base_x_minus90_fixed_tcp'
SLOW_X_ACTIONS = (BASE_X_LOWER, jaw_pivot.ACTION, FIXED_WRIST_X, gripper_local_z.ACTION)
SHORTCUTS = {
    gripper_local_z.ACTION: gripper_local_z.NAME,
    FIXED_WRIST_X: '手腕固定 · 基座 X −90°',
    jaw_pivot.ACTION: jaw_pivot.NAME,
    BASE_X_LOWER: BASE_X_LOWER_NAME,
    'relative_base_x90': '绕底座 X 轴 +90°',
    'relative_base_x_minus90': '绕底座 X 轴 −90°',
    'relative_base_x_back': '沿底座 X 轴后退',
    'relative_base_x': '沿底座 X 轴前进',
}


def shortcut_speed(action, client, speed_deg_s):
    # Only G11 sends the operator-confirmed initial-position setting for spin.
    # Keep the commissioned defaults for every other caller and shortcut.
    if (action == gripper_local_z.ACTION and isinstance(client, str)
            and client.startswith('g11-presets-')):
        from agx_arm_bridge.motion_speed import positive_speed
        return positive_speed(speed_deg_s, '夹爪自转关节速度 °/s')
    return 4. if action in SLOW_X_ACTIONS else 10.


def validate_distance(value):
    if type(value) not in (int,float) or not math.isfinite(value) or not .1 <= value <= 100.:
        raise ValueError('X 移动距离须为 0.1–100 mm')
    return float(value)


def shortcut_target(position, quaternion, action, distance_mm=None, *, model_xml=None, speed_deg_s=4.):
    if action == gripper_local_z.ACTION:
        return gripper_local_z.target(position, quaternion, model_xml, speed_deg_s=speed_deg_s)
    if action == jaw_pivot.ACTION:
        return jaw_pivot.target(position, quaternion)
    if action == BASE_X_LOWER:
        from agx_arm_bridge.base_x_lower import target
        return target(position, quaternion)
    if action not in SHORTCUTS:
        raise ValueError('未知相对运动')
    p, q = list(position), list(quaternion)
    if len(p) != 3 or len(q) != 4 or not all(math.isfinite(v) for v in p + q):
        raise ValueError('当前 TCP 位姿无效')
    norm = math.sqrt(sum(v*v for v in q))
    if norm < 1e-6:
        raise ValueError('当前 TCP 姿态无效')
    q = [v/norm for v in q]
    if action in ('relative_base_x','relative_base_x_back'):
        distance=validate_distance(distance_mm)
        direction=-1 if action=='relative_base_x_back' else 1
        return {'p': [p[0]+direction*distance/1000., p[1], p[2]], 'q': q}, distance/5., []
    # Left multiplication applies a world/base X rotation at the current TCP,
    # not a tool-local rotation or an orbit around the robot base origin.
    direction=-1 if action in ('relative_base_x_minus90', FIXED_WRIST_X) else 1
    x, y, z, w = q
    waypoints = []
    for degrees in range(2, 91, 2):
        degrees *= direction
        c, s = math.cos(math.radians(degrees)/2), math.sin(math.radians(degrees)/2)
        waypoints.append({'p': list(p), 'q': [c*x+s*w, c*y-s*z, c*z+s*y, c*w-s*x]})
    if action == FIXED_WRIST_X:
        from agx_arm_bridge.base_x_lower import MAX_JOINT_SPEED_DEG_S
        return waypoints[-1], 90. / MAX_JOINT_SPEED_DEG_S, waypoints
    return waypoints[-1], 9., waypoints


def check_wrist_path(trajectory, limits, fraction, operation='固定手腕旋转'):
    """A partial MoveIt path is diagnostic only, even if it ends near the goal."""
    from agx_arm_bridge.limit_recovery import TRIGGER_MARGIN
    if trajectory is not None:
        for point in trajectory.points:
            for name, value in zip(trajectory.joint_names, point.positions):
                lo, hi = limits[name]
                if not lo + TRIGGER_MARGIN <= value <= hi - TRIGGER_MARGIN:
                    raise ValueError(f'{operation}路径接近 {name} 限位，未执行运动')
    if fraction < .999999 or trajectory is None:
        raise ValueError(f'{operation}完整路径不可达（{fraction:.1%}），未执行运动')


def validate_x_path(trajectory, target, model_xml, direction=1):
    """Audit joint interpolation for fixed TCP, signed base X and endpoint."""
    import numpy as np
    from scipy.spatial.transform import Rotation
    from agx_arm_bridge.xyz_path_geometry import tcp_fk
    if type(direction) not in (int,float) or direction not in (-1,1):
        raise ValueError('旋转方向无效')
    if not model_xml or len(trajectory.points) < 2:
        raise ValueError('旋转轨迹或模型不完整')
    names, points = trajectory.joint_names, trajectory.points
    first = tcp_fk(dict(zip(names, points[0].positions)), model_xml)
    previous = 0.
    max_drift = max_axis = 0.
    for a, b in zip(points, points[1:]):
        jump = max(abs(y-x) for x, y in zip(a.positions, b.positions))
        count = max(4, math.ceil(jump/math.radians(1)))
        for fraction in np.linspace(0, 1, count+1):
            matrix = tcp_fk({n:x+(y-x)*fraction for n,x,y in zip(names,a.positions,b.positions)}, model_xml)
            drift = float(np.linalg.norm(matrix[:3,3]-first[:3,3]))
            relative = matrix[:3,:3] @ first[:3,:3].T
            angle = math.atan2(relative[2,1], relative[1,1])
            expected = Rotation.from_rotvec([angle,0,0]).as_matrix()
            axis_error = float(Rotation.from_matrix(expected.T @ relative).magnitude())
            if drift > .002 or axis_error > math.radians(.5):
                raise ValueError('X 旋转路径偏移超过 2 mm / 0.5°')
            progress = direction*angle
            if progress < -math.radians(.5) or progress > math.radians(90.5) or progress < previous-math.radians(.5):
                raise ValueError('X 旋转方向或角度异常')
            previous = progress
            max_drift, max_axis = max(max_drift,drift), max(max_axis,axis_error)
    final = tcp_fk(dict(zip(names, points[-1].positions)), model_xml)
    angular = Rotation.from_matrix(Rotation.from_quat(target['q']).as_matrix().T @ final[:3,:3]).magnitude()
    if np.linalg.norm(final[:3,3]-target['p']) > .002 or angular > math.radians(.5):
        raise ValueError('X 旋转轨迹终点未达到 90° 目标')
    return {'max_tcp_drift_mm':round(max_drift*1000,3),
            'max_axis_error_deg':round(math.degrees(max_axis),3)}


class ResidentShortcut:
    """Recovery-owned Cartesian execution; never retries an ambiguous start."""
    pid = unit = None

    def __init__(self, arm, action, recovery):
        self.arm, self.recovery = arm, recovery
        self.action = action
        self.seq = time.monotonic_ns()
        self.returncode = None
        self.deadline = time.monotonic()+5.
        self.target = None
        self.position_tolerance = .002
        self.done_deadline = None
        self.message = ''
        command = {'cmd':'xyz_move','client':'dog_ops_recovery','seq':self.seq,
                   'coordinate_mode':'shortcut','shortcut':action,'speed_mm_s':5.,
                   'distance_mm':recovery.get('distance_mm')}
        if action == gripper_local_z.ACTION:
            command['speed_deg_s'] = recovery.get('speed_deg_s', 4.)
        arm.submit(command)

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        snapshot = self.arm.snapshot()
        state = snapshot.get('xyz_operation') or {}
        event = snapshot.get('event') or {}
        if state.get('seq') != self.seq:
            if event.get('seq') == self.seq and event.get('type') == 'error':
                self.message = event.get('message','相对运动被拒绝')
                self.send_signal(None)
            elif time.monotonic() > self.deadline:
                self.message = '相对运动提交未确认'
                self.send_signal(None)
            return self.returncode
        self.target = state.get('target')
        self.position_tolerance = state.get('position_tolerance',.002)
        self.message = state.get('message','')
        if state.get('phase') in ('failed','stopped'):
            self.returncode = 1
        elif state.get('phase') == 'done':
            if self.verified(snapshot):
                self.returncode = 0
            elif self.done_deadline is None:
                self.done_deadline = time.monotonic()+2.
            elif time.monotonic()>self.done_deadline:
                self.message = '动作完成后真实反馈未通过到位核验'
                self.send_signal(None)
        else:
            self.arm.submit({'cmd':'xyz_heartbeat','client':'dog_ops_recovery','seq':self.seq})
        return self.returncode

    def verified(self, snapshot):
        t = snapshot.get('telemetry') or {}
        state = snapshot.get('xyz_operation') or {}
        if (not t.get('fresh') or t.get('error') or t.get('busy') or t.get('controller_active')
                or t.get('stop_pending') or not snapshot.get('execution_ready')
                or state.get('seq') != self.seq or state.get('phase') != 'done' or not self.target):
            return False
        try:
            from agx_arm_bridge.arm_bridge import orientation_distance
            if self.action in (jaw_pivot.ACTION, gripper_local_z.ACTION):
                if not jaw_pivot.center_error(t['p'], t['q'], self.target) <= jaw_pivot.MAX_DRIFT_M:
                    return False
            return (math.dist(t['p'], self.target['p']) <= self.position_tolerance
                    and orientation_distance(t['q'], self.target['q']) <= math.radians(.5))
        except (KeyError, TypeError, ValueError):
            return False

    def send_signal(self, sig):
        self.arm.submit({'cmd':'stop','client':'dog_ops_recovery','seq':self.seq})
        self.returncode = 1

    def terminate(self):
        self.send_signal(None)

    def wait(self, timeout):
        return self.returncode
