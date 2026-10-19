"""User speed validation; no application-defined upper velocity ceiling."""
import math


def positive_speed(value, label='速度'):
    if isinstance(value, bool):
        raise ValueError(f'{label}必须是大于零的有限数值')
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{label}必须是大于零的有限数值') from exc
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f'{label}必须是大于零的有限数值')
    return result


def target_duration(position, quaternion, target, linear, angular):
    linear = positive_speed(linear, '平移速度 mm/s')
    angular = positive_speed(angular, '旋转速度 °/s')
    norm = math.sqrt(sum(v*v for v in quaternion)*sum(v*v for v in target['q']))
    if norm <= 0:
        raise ValueError('末端姿态无效')
    angle = 2*math.acos(min(1., abs(sum(a*b for a,b in zip(quaternion,target['q'])))/norm))
    seconds = max(math.dist(position, target['p'])*1000/linear, math.degrees(angle)/angular)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError('目标与当前位置相同或运动时长无效')
    return seconds


from functools import lru_cache

@lru_cache(maxsize=1)
def model_speed_limits():
    from pathlib import Path
    import yaml
    from ament_index_python.packages import get_package_share_directory
    path=Path(get_package_share_directory('agx_arm_moveit'))/'config/joint_limits.yaml'
    raw=yaml.safe_load(path.read_text())['joint_limits']
    result={}
    for name,item in raw.items():
        if name.startswith('joint'):
            if not item.get('has_velocity_limits') or not item.get('has_acceleration_limits'):
                raise ValueError('模型缺少关节速度或加速度上限')
            result[name]=(positive_speed(item['max_velocity']),positive_speed(item['max_acceleration']))
    return result


def trajectory_speed_scale(trajectory, desired_duration, limits):
    """Retime up or down while bounding the controller's interpolated joint rates."""
    import numpy as np
    names=trajectory.joint_names;points=trajectory.points
    if not points or set(names)!=set(limits) or len(names)!=len(limits):
        raise ValueError('轨迹缺少完整模型关节')
    times=[p.time_from_start.sec+p.time_from_start.nanosec/1e9 for p in points]
    if not all(math.isfinite(t) and t>=0 for t in times) or times[-1]<=0:
        raise ValueError('轨迹时间无效')
    scale=positive_speed(desired_duration,'轨迹时长')/times[-1]
    peak_v=dict.fromkeys(names,0.);peak_a=dict.fromkeys(names,0.)
    for p in points:
        if len(p.positions)!=len(names) or not all(math.isfinite(q) for q in p.positions):
            raise ValueError('轨迹位置无效')
        for values,peaks in [(p.velocities,peak_v),(p.accelerations,peak_a)]:
            if values and (len(values)!=len(names) or not all(math.isfinite(v) for v in values)):
                raise ValueError('轨迹导数无效')
            for name,value in zip(names,values):peaks[name]=max(peaks[name],abs(value))
    for i,(a,b) in enumerate(zip(points,points[1:])):
        dt=times[i+1]-times[i]
        if dt<=0:raise ValueError('轨迹时间必须递增')
        scale=max(scale,1e-9/dt)
        derivatives=len(a.velocities)==len(names) and len(b.velocities)==len(names)
        if not derivatives:
            # Do not compress a path whose interpolation derivatives are unknown.
            scale=max(scale,1.)
        for j,name in enumerate(names):
            q0,q1=a.positions[j],b.positions[j]
            peak_v[name]=max(peak_v[name],abs(q1-q0)/dt)
            if not derivatives:continue
            c0=q0;c1=a.velocities[j]*dt
            if len(a.accelerations)==len(names) and len(b.accelerations)==len(names):
                c2=.5*a.accelerations[j]*dt*dt
                A=q1-c0-c1-c2;B=b.velocities[j]*dt-c1-2*c2;C=b.accelerations[j]*dt*dt-2*c2
                coeff=[c0,c1,c2,10*A-4*B+.5*C,-15*A+7*B-C,6*A-3*B+.5*C]
            else:
                d=q1-q0;v1=b.velocities[j]*dt
                coeff=[c0,c1,3*d-2*c1-v1,-2*d+c1+v1]
            velocity=np.polynomial.polynomial.polyder(coeff)/dt
            acceleration=np.polynomial.polynomial.polyder(velocity)/dt
            for poly,peaks in [(velocity,peak_v),(acceleration,peak_a)]:
                roots=np.polynomial.polynomial.polyroots(np.polynomial.polynomial.polyder(poly))
                samples=[0.,1.]+[float(z.real) for z in roots if abs(z.imag)<1e-9 and 0<z.real<1]
                peaks[name]=max(peaks[name],max(abs(float(np.polynomial.polynomial.polyval(u,poly))) for u in samples))
    for name in names:
        v,a=limits[name];v=positive_speed(v);a=positive_speed(a)
        scale=max(scale,peak_v[name]/v,math.sqrt(peak_a[name]/a))
    if not math.isfinite(scale) or times[-1]*scale>=2_147_483_647:
        raise ValueError('轨迹时长超出控制器范围')
    return scale,times[-1]*scale
