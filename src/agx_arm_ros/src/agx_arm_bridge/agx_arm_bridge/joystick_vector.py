"""Validated Cartesian joystick rates and measured deviation guards."""
import math
from agx_arm_bridge.rpy_control import rpy_angular_velocity


def vector_command(data):
    mode = data.get('joystick_space')
    values = data.get('joystick_axes')
    frame = data.get('joystick_frame')
    if mode not in ('xyz', 'rpy') or not isinstance(values, (list, tuple)) or len(values) != 3:
        raise ValueError('机械臂摇杆模式或轴数无效')
    if type(frame) is not int or frame < 0:
        raise ValueError('机械臂摇杆帧号无效')
    if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1 for v in values):
        raise ValueError('机械臂摇杆轴值无效')
    norm = max(1., math.sqrt(sum(v*v for v in values)))
    return mode, tuple(v/norm for v in values), frame


def signature(axes):
    return tuple(0 if v == 0 else (1 if v > 0 else -1) for v in axes)


def quaternion_rpy(q):
    if len(q) != 4 or not all(math.isfinite(v) for v in q):
        raise ValueError('末端姿态反馈无效')
    norm = math.sqrt(sum(v*v for v in q))
    if norm < .5:
        raise ValueError('末端姿态反馈无效')
    x,y,z,w = (v/norm for v in q)
    return (math.atan2(2*(w*x+y*z),1-2*(x*x+y*y)),
            math.asin(max(-1.,min(1.,2*(w*y-z*x)))),
            math.atan2(2*(w*z+x*y),1-2*(y*y+z*z)))


def angle_delta(a, b):
    return [math.degrees(math.atan2(math.sin(y-x), math.cos(y-x))) for x,y in zip(quaternion_rpy(a),quaternion_rpy(b))]


def vector_deviation(origin_p, origin_q, segment_p, segment_q, p, q, mode, axes):
    # The fixed-mode invariant never resets when stick direction changes.
    if mode == 'xyz':
        if any(abs(v) > 2. for v in angle_delta(origin_q,q)):
            return '平移时末端姿态偏差超过 2°'
        delta = [(b-a)*1000 for a,b in zip(segment_p,p)]
    else:
        if any(abs(b-a)*1000 > 2. for a,b in zip(origin_p,p)):
            return '调整姿态时末端位置偏差超过 2 mm'
        delta = angle_delta(segment_q,q)
    for sign, value in zip(signature(axes), delta):
        if sign == 0 and abs(value) > 2.:
            return '末端偏离未操作的摇杆轴'
        if sign and sign*value < -1.:
            return '末端沿摇杆指令反向移动'
    return None


def vector_twist(mode, axes, linear, angular, q):
    if mode == 'xyz':
        return tuple(v*linear for v in axes), (0.,0.,0.)
    columns = [rpy_angular_velocity(q,i,v*angular) for i,v in enumerate(axes)]
    omega = tuple(sum(c[i] for c in columns) for i in range(3))
    # RPY columns need not be orthogonal: bound physical angular speed too.
    scale = max(1.,math.sqrt(sum(v*v for v in omega))/angular) if angular > 0 else 1.
    return (0.,0.,0.), tuple(v/scale for v in omega)
