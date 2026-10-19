"""Map a ZYX Euler angle rate to angular velocity in base_link."""
import math


def rpy_angular_velocity(quaternion, axis, rate):
    """Return base-frame angular velocity for Roll, Pitch, or Yaw motion."""
    if axis not in (0, 1, 2) or not math.isfinite(rate):
        raise ValueError('姿态轴或速度无效')
    if len(quaternion) != 4 or not all(math.isfinite(v) for v in quaternion):
        raise ValueError('末端姿态反馈无效')
    x, y, z, w = quaternion
    norm = math.sqrt(x*x+y*y+z*z+w*w)
    if norm < .5:
        raise ValueError('末端姿态反馈无效')
    x, y, z, w = (v/norm for v in (x, y, z, w))
    yaw = math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z))
    pitch = math.asin(max(-1., min(1., 2*(w*y-z*x))))
    if axis == 0:
        return (rate*math.cos(yaw)*math.cos(pitch),
                rate*math.sin(yaw)*math.cos(pitch),
                -rate*math.sin(pitch))
    if axis == 1:
        return (-rate*math.sin(yaw), rate*math.cos(yaw), 0.)
    return (0., 0., rate)
