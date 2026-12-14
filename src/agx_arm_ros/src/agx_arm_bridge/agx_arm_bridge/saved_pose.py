"""Backend-owned seven-joint returns, with feedback and execution deadlines."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.saved_pose')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import math
from agx_arm_bridge.motion_speed import positive_speed, model_speed_limits, trajectory_speed_scale
from agx_arm_bridge.initial_pose import load_initial_target
import time

# User speed is applied by retiming; model joint limits remain active.
POSE_SPEED_MULTIPLIER = 3.0
POSE_VELOCITY_SCALING = 1.0
POSE_ACCELERATION_SCALING = 1.0
POSE_MAX_VELOCITY = math.radians(3) * POSE_SPEED_MULTIPLIER
POSE_MAX_ACCELERATION = math.radians(3) * POSE_SPEED_MULTIPLIER**2

POSE_NAME = '阀门识别位置'
TARGET = dict(zip([f'joint{i}' for i in range(1,8)], [
    -1.2903568225844477, -1.6764061998330735, 0.11842058974781526,
    1.2152902114561717, 1.273043156404664, 0.5252393850951735,
    1.5348076376187736]))

ROTATION_TARGET = dict(zip(TARGET, [
    math.radians(64.7), math.radians(-86.4), math.radians(-41.1),
    math.radians(67.1), math.radians(-62.9), math.radians(-34.7),
    math.radians(67.4)]))
HANDLE_HORIZONTAL_TARGET = dict(zip(TARGET, [
    math.radians(3.4), math.radians(30.2), math.radians(1.1),
    math.radians(83.5), math.radians(-0.5), math.radians(-2.6),
    math.radians(-32.4)]))
HANDLE_VERTICAL_TARGET = dict(zip(TARGET, [
    math.radians(7.6), math.radians(-15.7), math.radians(0.4),
    math.radians(30.0), math.radians(-3.8), math.radians(3.5),
    math.radians(50.2)]))
POSES = {'recognition': (POSE_NAME, TARGET),
         'rotation': ('旋转阀门的位置', ROTATION_TARGET),
         'handle_horizontal': ('按把手的位置（水平方向）', HANDLE_HORIZONTAL_TARGET),
         'handle_vertical': ('按把手的位置（垂直方向）', HANDLE_VERTICAL_TARGET)}


def select_pose(data, limits):
    key = data.get('pose_id', 'recognition')
    if isinstance(key,str) and key.startswith('custom-'):
        from agx_arm_bridge.custom_poses import CustomPoses
        return CustomPoses().get(key,limits)
    if key == 'control_initial':
        from agx_arm_bridge.operator_poses import load_control_initial
        name, target = '初始位置（可直接点动）', load_control_initial(limits=limits)
    elif key == 'stow':
        name, target = '收纳位置', load_initial_target(limits=limits)
    elif key == 'initial':
        # Legacy internal boot/navigation target remains the transport stow.
        name, target = '初始位置', load_initial_target(limits=limits)
    else:
        if key not in POSES:
            raise ValueError('未知的记录位置')
        name, target = POSES[key]
    for joint, value in target.items():
        lo, hi = limits[joint]
        if not lo <= value <= hi:
            raise ValueError(f'{name}：{joint} {math.degrees(value):.3f}° 超出模型限位 '
                             f'{math.degrees(lo):.3f}°～{math.degrees(hi):.3f}°')
    return key, name, dict(target)


def validate_path(trajectory, target, actual, limits, speed_deg_s=9., model_limits=None, *, recovery_start=False):
    requested_velocity = math.radians(positive_speed(speed_deg_s, '关节速度 °/s'))
    names=trajectory.joint_names
    if len(names)!=7 or len(set(names))!=7 or set(names)!=set(target) or set(target)!=set(limits) or not trajectory.points:
        raise ValueError('规划轨迹缺少完整七关节')
    for name,q in target.items():
        if not math.isfinite(q) or not limits[name][0] <= q <= limits[name][1]:
            raise ValueError('轨迹目标超出关节限位：'+name)
    if recovery_start:
        from agx_arm_bridge.limit_recovery import validate_retreat_path
        validate_retreat_path(trajectory, actual, target, limits)
    previous=None;peak=0.;peak_acc=0.
    for index,point in enumerate(trajectory.points):
        stamp=point.time_from_start.sec+point.time_from_start.nanosec/1e9
        if not math.isfinite(stamp) or stamp<0 or len(point.positions)!=7:
            raise ValueError('轨迹时间或关节数据无效')
        for name,q in zip(names,point.positions):
            lo,hi = limits[name]
            if not math.isfinite(q):
                raise ValueError('轨迹关节数据无效：'+name)
            if not lo <= q <= hi:
                # Only the separately validated, monotonic inward retreat can
                # include a measured start up to the existing .002 rad guard.
                inward = recovery_start and lo-.002 <= actual[name] <= hi+.002 and (
                    (actual[name] > hi and hi < q <= actual[name]+1e-9) or
                    (actual[name] < lo and actual[name]-1e-9 <= q < lo))
                if not inward:
                    raise ValueError(f'轨迹点 {index}：{name}={math.degrees(q):.3f}° 超出限位 '
                                     f'{math.degrees(lo):.3f}°～{math.degrees(hi):.3f}°')
        if previous:
            dt=stamp-previous[0]
            if dt<=0:raise ValueError('轨迹时间必须递增')
            peak=max(peak,max(abs(a-b)/dt for a,b in zip(point.positions,previous[1])))
        for v in point.velocities:
            if not math.isfinite(v):raise ValueError('轨迹速度无效')
            peak=max(peak,abs(v))
        for a in point.accelerations:
            if not math.isfinite(a):raise ValueError('轨迹加速度无效')
            peak_acc=max(peak_acc,abs(a))
        previous=(stamp,list(point.positions))
    first=dict(zip(names,trajectory.points[0].positions));last=dict(zip(names,trajectory.points[-1].positions))
    if max(abs(first[n]-actual[n]) for n in target)>.008:raise ValueError('轨迹起点与真实关节不一致')
    if max(abs(last[n]-target[n]) for n in target)>math.radians(.1):raise ValueError('规划终点偏离记录位置，已拒绝执行')
    seconds=previous[0]
    if not 0<seconds<2_147_483_647:raise ValueError('轨迹时长无效')
    if model_limits is None:
        scale=max(1.,peak/requested_velocity)
    else:
        rate_limits={n:(min(v,requested_velocity),a) for n,(v,a) in model_limits.items()}
        scale,_=trajectory_speed_scale(trajectory,max(1e-9,seconds*peak/requested_velocity),rate_limits)
    if seconds*scale>=2_147_483_647:raise ValueError('轨迹时长超出控制器范围')
    return first,seconds,scale


class SavedPoseControl:
    def init_saved_pose(self):
        self.saved_pose_active=False
        self.saved_pose_target=dict(TARGET)
        self.saved_pose_operation={'phase':'idle','name':POSE_NAME,'joint_deg':[round(math.degrees(v),3) for v in TARGET.values()]}
        self.saved_pose_client=None;self.saved_pose_seq=None;self.saved_pose_heartbeat_at=0.
        self.saved_pose_deadline=0.;self.saved_pose_anchor=None;self.saved_pose_stable_at=0.

    def saved_pose_receive(self,message):
        if not self.saved_pose_active:return
        kind=message.get('type')
        if kind=='execute' and isinstance(message.get('ok'),bool):
            if not message['ok']:self._stop(message.get('message','返回失败'))
            self.saved_pose_operation.update(phase='done' if message['ok'] else 'failed',message=message.get('message','已到记录位置'))
            self.saved_pose_active=False;self.owner=None
        elif kind in ('stopped','error'):
            self.saved_pose_active=False;self.owner=None
            if kind=='error':self._stop(message.get('message','位置操作异常'))
            self.saved_pose_operation.update(phase='stopped',message=message.get('message','已请求停止'))

    def assert_recovery_deadline(self):
        if (self.saved_pose_operation.get('pose_id') == 'limit_retreat'
                and time.monotonic() >= self.saved_pose_deadline):
            raise TimeoutError('限位恢复超过 5 秒，已请求停止；请检查反馈与现场状态')

    def tick_saved_pose(self):
        if not self.saved_pose_active:return
        now=time.monotonic()
        if now>=self.saved_pose_deadline:
            self.saved_pose_operation.update(stop_reason='execution_timeout')
            message = ('限位恢复超过 5 秒，已请求停止；原操作不会续跑'
                       if self.saved_pose_operation.get('pose_id') == 'limit_retreat'
                       else self.saved_pose_operation['name']+'执行超时：规划或实际到位核验未在期限内完成')
            self._stop(message)
            self.saved_pose_operation.update(phase='failed',message=message)
            return
        if (min(self.joints_at,self.status_at,self.tcp_at)<now-.8 or self.status.err_status
                or self.status.ctrl_mode!=1 or any(self.status.communication_status_joint)):
            self._stop('记录位置执行反馈过期或设备故障');return
        from agx_arm_bridge.wrist_rotation import WRIST_ROTATIONS
        if self.saved_pose_operation.get('pose_id') in WRIST_ROTATIONS:
            actual=dict(zip(self.joints.name,self.joints.position))
            if any(n not in actual or abs(actual[n]-q)>math.radians(.15) for n,q in self.saved_pose_target.items() if n!='joint7'):
                self._stop('夹爪旋转时其他关节位置发生变化，已停止');return
        if self.busy=='verifying':
            actual=dict(zip(self.joints.name,self.joints.position))
            if any(n not in actual or abs(actual[n]-q)>math.radians(.15) for n,q in self.saved_pose_target.items()) or self.arm_action_active:
                self.saved_pose_anchor=None;return
            if self.saved_pose_anchor is None or any(abs(actual[n]-self.saved_pose_anchor[n])>.001 for n in self.saved_pose_target):
                self.saved_pose_anchor=actual;self.saved_pose_stable_at=now;return
            if now-self.saved_pose_stable_at>.8:
                self.busy=None;self.plan=None;self.joint_verify_target=None
                self.receive({'type':'execute','ok':True,'message':'真实七关节已到'+self.saved_pose_operation['name']+'并停稳'})

    def start_saved_pose(self,data,recovery_target=None):
        from moveit_msgs.srv import GetMotionPlan
        from moveit_msgs.msg import Constraints,JointConstraint
        from agx_arm_bridge import arm_bridge
        from agx_arm_bridge.wrist_rotation import WRIST_ROTATIONS, wrist_target
        wrist = data.get('pose_id') in WRIST_ROTATIONS
        if wrist:
            if recovery_target is not None or data.get('client')!='dog_ops_recovery' or not self.recovery_active:
                raise ValueError('夹爪旋转必须经已确认的统一操作会话提交')
            pose_id=data['pose_id'];pose_name=WRIST_ROTATIONS[pose_id]
            target=wrist_target(self._healthy(),pose_id,arm_bridge.JOINT_LIMITS)
        elif recovery_target is None:
            pose_id, pose_name, target = select_pose(data, arm_bridge.JOINT_LIMITS)
        else:
            from agx_arm_bridge.limit_recovery import retreat_target
            expected=retreat_target(self._healthy(recovery=True),arm_bridge.JOINT_LIMITS)
            if expected is None or set(recovery_target)!=set(expected) or any(abs(expected[n]-recovery_target[n])>.001 for n in expected):
                raise ValueError('自动限位回退目标已变化')
            pose_id,pose_name,target='limit_retreat','自动限位向内回退',dict(recovery_target)
        token=str(data.get('client',''));seq=int(data['seq'])
        if not token or len(token)>100 or seq<0:raise ValueError('位置操作会话无效')
        if self.sequence_cancelled(token,seq):raise ValueError('本次位置动作已取消，请重新点击')
        if self.saved_pose_active or self.xyz_active or self.busy or self.hold_active or self.arm_action_active or self.gripper_action_active or self.gripper_busy:
            raise ValueError('请等待当前操作结束')
        if self.workflow_owner or self.teach_active or self.teach_pending or self.reseed_required:
            raise ValueError('请退出示教或阀门作业，等待控制器对齐')
        actual=self._healthy(recovery=recovery_target is not None)
        if not self.workflow_sample()['execution_ready']:raise ValueError('请先点击一键启动，确认模式 1、使能和规划已就绪')
        if not self.joint_plan_client.service_is_ready():raise ValueError('关节规划服务未就绪')
        speed_deg_s=positive_speed(data.get('speed_deg_s',9.), '关节速度 °/s')
        if wrist:
            target=wrist_target(actual,pose_id,arm_bridge.JOINT_LIMITS)
            speed_deg_s=10.
        self.saved_pose_target=target
        self.saved_pose_operation={'phase':'planning','pose_id':pose_id,'name':pose_name,
            'joint_deg':[round(math.degrees(v),3) for v in target.values()], 'speed_deg_s':speed_deg_s}
        self.saved_pose_active=True;self.saved_pose_client=self.owner=token;self.saved_pose_seq=seq
        from agx_arm_bridge.limit_recovery import RECOVERY_TIMEOUT_S
        self.saved_pose_heartbeat_at=time.monotonic()
        self.saved_pose_deadline=self.saved_pose_heartbeat_at+(RECOVERY_TIMEOUT_S if recovery_target is not None else 15)
        self.saved_pose_operation.update(phase='planning',seq=seq,client=token,message='正在规划'+pose_name+'路径')
        self.operation_generation+=1;generation=self.operation_generation
        self.busy='planning';self.plan=self.plan_seq=None
        req=GetMotionPlan.Request();r=req.motion_plan_request
        r.group_name='arm';r.start_state.joint_state=self.joints;r.start_state.is_diff=True
        r.allowed_planning_time=5.;r.num_planning_attempts=3
        r.max_velocity_scaling_factor=POSE_VELOCITY_SCALING
        r.max_acceleration_scaling_factor=POSE_ACCELERATION_SCALING
        constraints=Constraints()
        constraints.joint_constraints=[JointConstraint(joint_name=n,position=q,tolerance_above=.0001,tolerance_below=.0001,weight=1.) for n,q in target.items()]
        r.goal_constraints=[constraints]
        if wrist:
            # Only joint7 may change, throughout the collision-checked path.
            r.path_constraints=Constraints()
            r.path_constraints.joint_constraints=[JointConstraint(joint_name=n,position=q,tolerance_above=1e-7,tolerance_below=1e-7,weight=1.) for n,q in actual.items() if n in arm_bridge.JOINT_LIMITS and n!='joint7']
            for c in constraints.joint_constraints:
                if c.joint_name!='joint7':c.tolerance_above=c.tolerance_below=1e-8
        try:
            self.joint_plan_client.call_async(req).add_done_callback(lambda f:self.saved_pose_planned(f,generation,seq,actual))
        except Exception:
            _exception_logger.warning('saved_pose.SavedPoseControl.start_saved_pose: exception handled (details omitted)')
            self._stop('无法提交位置规划');raise

    def saved_pose_planned(self,future,generation,seq,actual):
        if generation!=self.operation_generation or not self.saved_pose_active or self.busy!='planning':return
        from agx_arm_bridge import arm_bridge
        from moveit_msgs.msg import DisplayTrajectory
        try:
            self.assert_recovery_deadline()
            response=future.result().motion_plan_response
            if response.error_code.val!=1:raise ValueError('位置路径规划失败：'+str(response.error_code.val))
            tr=response.trajectory.joint_trajectory
            first,seconds,scale=validate_path(tr,self.saved_pose_target,actual,arm_bridge.JOINT_LIMITS,self.saved_pose_operation['speed_deg_s'],model_speed_limits(),
                recovery_start=self.saved_pose_operation.get('pose_id')=='limit_retreat')
            from agx_arm_bridge.wrist_rotation import WRIST_ROTATIONS, validate_wrist_path
            if self.saved_pose_operation.get('pose_id') in WRIST_ROTATIONS:
                validate_wrist_path(tr,actual,self.saved_pose_target)
            if self.saved_pose_operation.get('pose_id') == 'limit_retreat':
                # Keep the real-feedback stable window; reject an over-budget path
                # rather than accelerating it or shortening verification.
                if time.monotonic()+seconds*scale+.8 >= self.saved_pose_deadline:
                    raise TimeoutError('限位恢复路径及停稳核验无法在 5 秒内完成，已取消；不提高恢复速度')
            for point in tr.points:
                ns=round((point.time_from_start.sec+point.time_from_start.nanosec/1e9)*scale*1e9)
                point.time_from_start.sec=ns//1000000000;point.time_from_start.nanosec=ns%1000000000
                point.velocities=[v/scale for v in point.velocities];point.accelerations=[a/scale**2 for a in point.accelerations]
            self.plan=response.trajectory;self.plan_start=first;self.plan_seq=seq;self.plan_at=time.monotonic()
            self.joint_verify_target=dict(self.saved_pose_target);self.hold_step_deg=1.
            p=self.tcp.pose;self.verify_target={'p':[p.position.x,p.position.y,p.position.z],'q':[p.orientation.x,p.orientation.y,p.orientation.z,p.orientation.w]}
            view=DisplayTrajectory();view.trajectory_start.joint_state=self.joints;view.trajectory=[self.plan];self.visual_plan.publish(view)
            self.busy=None
            self._check_execution_start(seq)
            self.assert_recovery_deadline()
            if self.saved_pose_operation.get('pose_id') != 'limit_retreat':
                self.saved_pose_deadline=time.monotonic()+seconds*scale+20
            self.saved_pose_operation.update(phase='executing',duration_s=round(seconds*scale,1),message='返回'+self.saved_pose_operation['name']+'，等待真实关节到位')
            if self.saved_pose_client in ('dog_ops_recovery', 'automatic-limit-retreat'):
                from std_srvs.srv import SetBool
                if not self._arm_jog_alignment()[0]:raise ValueError('规划状态未对齐，禁止开启输出')
                future = self.gate_service.call_async(SetBool.Request(data=True))
                self.busy = 'enabling'
                future.add_done_callback(lambda f:self._saved_pose_gate_ready(f,generation,seq))
            else:
                self.execute_plan({'seq':seq})
        except Exception as exc:
            _safety_logger.error('saved_pose.SavedPoseControl.saved_pose_planned: exception handled (details omitted)')
            self._stop(str(exc));self.saved_pose_operation.update(phase='failed',message=str(exc))


    def _saved_pose_gate_ready(self, future, generation, seq):
        from std_srvs.srv import SetBool
        try:
            if generation != self.operation_generation or not self.saved_pose_active or self.busy != 'enabling':
                raise ValueError('回位已取消，关闭输出门')
            self.assert_recovery_deadline()
            if not future.result().success:raise ValueError('轨迹输出门未确认开启')
            self.busy=None
            self._check_execution_start(seq)
            self.execute_plan({'seq':seq})
        except Exception as exc:
            _safety_logger.error('saved_pose._saved_pose_gate_ready: gate or execution admission failed; closing output (details omitted)')
            self.gate_service.call_async(SetBool.Request(data=False))
            self._stop(str(exc))
            self.saved_pose_operation.update(phase='failed',message=str(exc))
