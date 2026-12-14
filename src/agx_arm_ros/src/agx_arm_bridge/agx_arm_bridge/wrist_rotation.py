"""Bounded joint7 rotation only. Never reposition the other six joints."""
import math
import time

WRIST_ROTATIONS = {'gripper_wrist_plus90': '夹爪正转 90°（仅末端关节）',
                   'gripper_wrist_minus90': '夹爪反转 90°（仅末端关节）'}
RETIRED_ROTATIONS = frozenset(('relative_base_x90','relative_base_x_minus90',
                             'prepare_base_x90','prepare_base_x_minus90'))
RETIRED_MESSAGE = '旧整臂旋转操作已停用，请刷新网页或更新 G11，使用夹爪正转／反转'
FIXED_TOLERANCE = 1e-6


def wrist_target(actual, action, limits):
    if action not in WRIST_ROTATIONS:
        raise ValueError('未知夹爪旋转动作')
    names = {f'joint{i}' for i in range(1,8)}
    if not names <= set(actual) or set(actual)-names-{'gripper'} or set(limits) != names:
        raise ValueError('夹爪旋转需要完整七关节反馈')
    actual={n:actual[n] for n in limits}
    for n,q in actual.items():
        if type(q) not in (int,float) or not math.isfinite(q) or not limits[n][0] <= q <= limits[n][1]:
            raise ValueError('关节反馈无效或超限：'+n)
    direction = 1 if action == 'gripper_wrist_plus90' else -1
    target = dict(actual)
    target['joint7'] += direction*math.pi/2
    lo,hi = limits['joint7']
    if not lo-1e-7 <= target['joint7'] <= hi+1e-7:
        available = hi-actual['joint7'] if direction>0 else actual['joint7']-lo
        raise ValueError(f'末端关节当前 {math.degrees(actual["joint7"]):.2f}°，此方向仅剩 {math.degrees(available):.2f}°，不足 90°；其他关节保持不动')
    target['joint7']=min(hi,max(lo,target['joint7']))  # URDF decimal roundoff only (< 1e-7 rad).
    return target


def validate_wrist_path(trajectory, actual, target):
    names=trajectory.joint_names
    if len(names)!=7 or set(names)!=set(target) or len(trajectory.points)<2:
        raise ValueError('夹爪旋转轨迹不完整')
    delta=target['joint7']-actual['joint7'];direction=1 if delta>0 else -1
    if abs(abs(delta)-math.pi/2)>1e-7:
        raise ValueError('夹爪旋转目标必须为相对 90°')
    previous=0.
    for p in trajectory.points:
        if len(p.positions)!=7 or any(not math.isfinite(q) for q in p.positions):
            raise ValueError('夹爪旋转轨迹数据无效')
        q=dict(zip(names,p.positions))
        if any(abs(q[n]-actual[n])>FIXED_TOLERANCE or abs(target[n]-actual[n])>1e-12 for n in names if n!='joint7'):
            raise ValueError('规划试图移动其他关节，已拒绝执行夹爪旋转')
        for rates in (p.velocities,p.accelerations):
            if rates and (len(rates)!=7 or any(not math.isfinite(v) or (n!='joint7' and abs(v)>FIXED_TOLERANCE) for n,v in zip(names,rates))):
                raise ValueError('其他关节速度或加速度不为零')
        progress=direction*(q['joint7']-actual['joint7'])
        if not -FIXED_TOLERANCE<=progress<=math.pi/2+FIXED_TOLERANCE or progress<previous-FIXED_TOLERANCE:
            raise ValueError('夹爪旋转路径反向或越过目标')
        previous=progress
    if abs(previous-math.pi/2)>math.radians(.1):
        raise ValueError('夹爪旋转未规划到完整 90°')


class ResidentWristRotation:
    pid = unit = None
    def __init__(self, arm, action, recovery):
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        self.arm=arm;self.seq=time.monotonic_ns();self.returncode=None;self.message=''
        s=arm.snapshot();t=s.get('telemetry') or {}
        if not t.get('fresh') or t.get('error') or not s.get('execution_ready'):
            raise ValueError('夹爪旋转需要新鲜、无故障且就绪的机械臂反馈')
        self.target=wrist_target({n:(t.get('joints') or {}).get(n) for n in JOINT_LIMITS},action,JOINT_LIMITS)
        self.deadline=time.monotonic()+5.
        arm.submit({'cmd':'saved_pose_move','client':'dog_ops_recovery','seq':self.seq,
                    'pose_id':action,'speed_deg_s':10.})

    def poll(self):
        if self.returncode is not None:return self.returncode
        s=self.arm.snapshot();state=s.get('saved_pose') or {};event=s.get('event') or {}
        if state.get('seq')!=self.seq:
            if event.get('seq')==self.seq and event.get('type')=='error':
                self.message=event.get('message','夹爪旋转被拒绝');self.send_signal(None)
            elif time.monotonic()>self.deadline:
                self.message='夹爪旋转提交未确认';self.send_signal(None)
        else:
            self.message=state.get('message','')
            if state.get('phase') in ('failed','stopped'):self.returncode=1
            elif state.get('phase')=='done':
                if self.verified(s):self.returncode=0
                else:
                    self.message='夹爪旋转结束但真实关节到位核验失败';self.send_signal(None)
        return self.returncode

    def verified(self,s):
        t=s.get('telemetry') or {};state=s.get('saved_pose') or {};q=t.get('joints') or {}
        return bool(t.get('fresh') and not t.get('error') and not s.get('fault_code')
            and s.get('execution_ready') and not any(t.get(k) for k in ('busy','controller_active','stop_pending','holding'))
            and state.get('seq')==self.seq and state.get('phase')=='done'
            and all(type(q.get(n)) in (int,float) and math.isfinite(q[n]) and abs(q[n]-v)<=math.radians(.15) for n,v in self.target.items()))

    def send_signal(self,sig):
        self.returncode=1
        self.arm.submit({'cmd':'stop','client':'dog_ops_recovery','seq':self.seq})
    def terminate(self):self.send_signal(None)
    def wait(self,timeout):return self.returncode
