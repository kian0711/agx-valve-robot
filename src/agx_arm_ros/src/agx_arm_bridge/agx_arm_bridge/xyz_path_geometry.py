"""Verify interpolated joint paths against the requested straight TCP path."""
import math
from functools import lru_cache
import numpy as np

@lru_cache(maxsize=1)
def tcp_chain(model_xml):
    import xml.etree.ElementTree as ET
    joints={j.find('child').attrib['link']:j for j in ET.fromstring(model_xml).findall('joint')}
    chain=[];link='tcp_link'
    while link!='base_link':
        j=joints[link];origin=j.find('origin');axis=j.find('axis')
        xyz=[float(v) for v in (origin.attrib.get('xyz','0 0 0') if origin is not None else '0 0 0').split()]
        rpy=[float(v) for v in (origin.attrib.get('rpy','0 0 0') if origin is not None else '0 0 0').split()]
        ax=[float(v) for v in (axis.attrib.get('xyz','1 0 0') if axis is not None else '1 0 0').split()]
        chain.append((j.attrib['name'],j.attrib['type'],xyz,rpy,ax));link=j.find('parent').attrib['link']
    return list(reversed(chain))

def axis_rotation(axis,angle):
    a=np.asarray(axis,dtype=float);a/=np.linalg.norm(a);x,y,z=a
    skew=np.array([[0,-z,y],[z,0,-x],[-y,x,0]])
    return np.eye(3)+math.sin(angle)*skew+(1-math.cos(angle))*(skew@skew)

def tcp_fk(positions,model_xml):
    result=np.eye(4)
    for name,kind,xyz,rpy,axis in tcp_chain(model_xml):
        origin=np.eye(4);origin[:3,3]=xyz
        origin[:3,:3]=axis_rotation([0,0,1],rpy[2])@axis_rotation([0,1,0],rpy[1])@axis_rotation([1,0,0],rpy[0])
        motion=np.eye(4)
        if kind in ('revolute','continuous'):motion[:3,:3]=axis_rotation(axis,positions[name])
        elif kind=='prismatic':motion[:3,3]=np.asarray(axis)*positions[name]
        elif kind!='fixed':raise ValueError('不支持的 TCP 模型关节')
        result=result@origin@motion
    return result

def validate_tcp_interpolation(trajectory,target,model_xml):
    if not model_xml:raise ValueError("尚未收到规划模型，禁止执行")
    from scipy.spatial.transform import Rotation
    names=trajectory.joint_names;points=trajectory.points
    start=tcp_fk(dict(zip(names,points[0].positions)),model_xml)[:3,3]
    end=np.asarray(target['p']);delta=end-start;length2=float(delta@delta)
    wanted=Rotation.from_quat(target['q']).as_matrix();max_dist=max_angle=0.
    for first,last in zip(points,points[1:]):
        jump=max(abs(b-a) for a,b in zip(first.positions,last.positions))
        count=max(4,math.ceil(jump/math.radians(1)))
        for fraction in np.linspace(0,1,count+1):
            state={n:a+(b-a)*fraction for n,a,b in zip(names,first.positions,last.positions)}
            matrix=tcp_fk(state,model_xml);p=matrix[:3,3]
            alpha=float(np.clip(((p-start)@delta)/length2,0,1)) if length2>1e-12 else 0.
            dist=float(np.linalg.norm(p-(start+alpha*delta)))
            angle=float(Rotation.from_matrix(wanted.T@matrix[:3,:3]).magnitude())
            max_dist=max(max_dist,dist);max_angle=max(max_angle,angle)
            if dist>.002:raise ValueError(f'XYZ 点间插值偏离接近直线 {dist*1000:.2f} mm，需重新规划')
            if angle>math.radians(.5):raise ValueError(f'XYZ 点间插值姿态偏差 {math.degrees(angle):.2f}°，需重新规划')
    final=tcp_fk(dict(zip(names,points[-1].positions)),model_xml)[:3,3]
    if np.linalg.norm(final-end)>.002:raise ValueError('XYZ 轨迹终点未到目标')
    return {'max_path_error_mm':round(max_dist*1000,3),'max_orientation_error_deg':round(math.degrees(max_angle),4),'checked_joint_interval_deg':1.0}


def validate_rpy_jog_interpolation(trajectory, axis, model_xml):
    """Check that a joint trajectory rotates the TCP without translating it."""
    if not model_xml:
        raise ValueError('尚未收到规划模型，禁止执行')
    if axis not in (3, 4, 5):
        raise ValueError('姿态轴无效')
    from scipy.spatial.transform import Rotation

    names, points = trajectory.joint_names, trajectory.points
    if not points:
        raise ValueError('姿态轨迹为空')
    first = tcp_fk(dict(zip(names, points[0].positions)), model_xml)
    start_p = first[:3, 3]
    start_rpy = Rotation.from_matrix(first[:3, :3]).as_euler('xyz')
    max_drift = max_other = 0.0
    for a, b in zip(points, points[1:]):
        jump = max(abs(y - x) for x, y in zip(a.positions, b.positions))
        count = max(4, math.ceil(jump / math.radians(1)))
        for fraction in np.linspace(0, 1, count + 1):
            state = {n: x + (y - x) * fraction
                     for n, x, y in zip(names, a.positions, b.positions)}
            matrix = tcp_fk(state, model_xml)
            drift = float(np.linalg.norm(matrix[:3, 3] - start_p))
            delta = Rotation.from_matrix(matrix[:3, :3]).as_euler('xyz') - start_rpy
            delta = np.arctan2(np.sin(delta), np.cos(delta))
            other = max(abs(delta[i]) for i in range(3) if i != axis - 3)
            max_drift = max(max_drift, drift)
            max_other = max(max_other, other)
            if drift > .002:
                raise ValueError(f'姿态轨迹点间末端位置偏移 {drift * 1000:.2f} mm')
            if other > math.radians(2):
                raise ValueError(f'姿态轨迹点间其他 RPY 轴偏移 {math.degrees(other):.2f}°')
    return {'max_tcp_drift_mm': round(max_drift * 1000, 3),
            'max_other_rpy_deg': round(math.degrees(max_other), 3)}
