"""Validate a single Cartesian translation in base_link; inputs are mm and mm/s."""
import math
from agx_arm_bridge.motion_speed import positive_speed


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
    speed=positive_speed(speed_mm_s, '平移速度 mm/s')
    if len(delta)!=3 or not all(math.isfinite(v) for v in delta):
        raise ValueError('XYZ 增量必须是三个有限数值，单位 mm')
    distance=math.sqrt(sum(v*v for v in delta))
    if distance<.01:raise ValueError('请填写至少一个非零位移增量')
    duration=distance/speed
    if not math.isfinite(duration):raise ValueError('运动时长无效')
    if len(position)!=3 or len(quaternion)!=4 or not all(math.isfinite(v) for v in position+quaternion):
        raise ValueError('当前 TCP 位姿反馈无效')
    return {'p':[position[i]+delta[i]/1000 for i in range(3)],'q':list(quaternion)},duration,min(.002,max(.0002,distance/4000))


def xyz_sampling_step(speed_mm_s):
    """Aim for 100 ms of Cartesian travel per IK sample, bounded in space."""
    speed=positive_speed(speed_mm_s, '平移速度 mm/s')
    return min(.002,max(.00025,speed*.1/1000))


def xyz_joint_velocity_limits():
    return _model_velocity_limits()


from functools import lru_cache
@lru_cache(maxsize=1)
def _model_velocity_limits():
    from pathlib import Path
    import xml.etree.ElementTree as ET
    from ament_index_python.packages import get_package_share_directory
    source=Path(get_package_share_directory('agx_arm_description'))/'agx_arm_urdf/nero/urdf/nero_description.urdf'
    return {j.attrib['name']:float(j.find('limit').attrib['velocity'])
            for j in ET.parse(source).findall('joint') if j.attrib['type']=='revolute'}


def validate_xyz_joint_path(trajectory, limits, sample_step_m=.001, velocity_limits=None, enforce_sample_jump=True):
    """Allow larger total travel, retaining joint limits and IK continuity."""
    names=trajectory.joint_names
    if len(names)!=len(limits) or set(names)!=set(limits) or not trajectory.points:
        raise ValueError('XYZ 轨迹缺少完整关节数据')
    previous=None
    previous_time=None
    jump_limit=math.radians(5.0)  # Geometry guard is independent of requested speed.
    for point in trajectory.points:
        if len(point.positions)!=len(names):raise ValueError('XYZ 轨迹关节数据不完整')
        current=dict(zip(names,point.positions))
        stamp=None
        if velocity_limits is not None:
            stamp=point.time_from_start.sec+point.time_from_start.nanosec/1e9
            if not math.isfinite(stamp) or stamp<0 or (previous_time is not None and stamp<=previous_time):
                raise ValueError('XYZ 轨迹采样时间无效')
        for name,q in current.items():
            if not math.isfinite(q) or not limits[name][0]<=q<=limits[name][1]:
                raise ValueError('XYZ 轨迹超出关节限位')
            delta=abs(q-previous[name]) if previous is not None else 0.0
            if enforce_sample_jump and delta>jump_limit:
                raise ValueError(f'XYZ {name} 相邻采样跳变 {math.degrees(delta):.2f}°，上限 {math.degrees(jump_limit):.2f}°，采样 {sample_step_m*1000:.2f} mm；路径逆解不连续')
            if velocity_limits is not None:
                maximum=velocity_limits.get(name)
                if maximum is None or not math.isfinite(maximum) or maximum<=0:
                    raise ValueError(f'缺少 {name} 有效速度上限')
                if point.velocities and (len(point.velocities)!=len(names) or any(not math.isfinite(v) for v in point.velocities)):
                    raise ValueError('XYZ 轨迹关节速度数据无效')
                if point.velocities and abs(point.velocities[names.index(name)])>maximum*1.01:
                    raise ValueError(f'XYZ {name} 轨迹关节速度超出模型上限')
                if previous_time is not None and delta/(stamp-previous_time)>maximum*1.01:
                    raise ValueError(f'XYZ {name} 相邻采样关节速度超出模型上限')
        previous=current
        previous_time=stamp
