"""Validate a single Cartesian translation in base_link; inputs are mm and mm/s."""
import math


def xyz_absolute_target(position, quaternion, target_mm, speed_mm_s):
    values=[float(v) for v in target_mm]
    if len(values)!=3 or not all(math.isfinite(v) for v in values):
        raise ValueError('末端目标 XYZ 必须是三个有限数值，单位 mm')
    target,duration,tolerance=xyz_target(position,quaternion,
        [values[i]-position[i]*1000 for i in range(3)],speed_mm_s)
    target['p']=[v/1000 for v in values]
    return target,duration,tolerance


def xyz_target(position, quaternion, increments_mm, speed_mm_s):
    delta=[float(v) for v in increments_mm]
    speed=float(speed_mm_s)
    if len(delta)!=3 or not all(math.isfinite(v) for v in delta):
        raise ValueError('XYZ 增量必须是三个有限数值，单位 mm')
    distance=math.sqrt(sum(v*v for v in delta))
    if distance<.01:raise ValueError('请填写至少一个非零位移增量')
    if distance>50.000001:raise ValueError('单次 XYZ 合成位移最多 50 mm')
    if not math.isfinite(speed) or not 1<=speed<=10:raise ValueError('平移速度范围为 1–10 mm/s')
    duration=distance/speed
    if duration>25:raise ValueError('本次运动超过 25 秒，请减小位移或调整速度')
    if len(position)!=3 or len(quaternion)!=4 or not all(math.isfinite(v) for v in position+quaternion):
        raise ValueError('当前 TCP 位姿反馈无效')
    return {'p':[position[i]+delta[i]/1000 for i in range(3)],'q':list(quaternion)},duration,min(.002,max(.0002,distance/4000))
