"""Bounds for continuous Servo output, independent of ROS and hardware."""
import math


def validate_servo_setpoint(names, positions, velocities, actual, limits):
    if len(names) != len(positions) or len(set(names)) != len(names) or set(names) != set(limits):
        raise ValueError('Servo 轨迹必须包含全部七个关节')
    if velocities and len(velocities) != len(names):
        raise ValueError('Servo 速度维数不匹配')
    target = dict(zip(names,positions))
    for name,value in target.items():
        lo,hi = limits[name]
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError('Servo 输出超出关节限位')
        if name not in actual or abs(value-actual[name]) > .02:
            raise ValueError('Servo 输出与实测位置偏差过大')
    if any(not math.isfinite(v) or abs(v) > math.radians(5.1) for v in velocities):
        raise ValueError('Servo 关节速度超限')
    return [target[name] for name in limits]
