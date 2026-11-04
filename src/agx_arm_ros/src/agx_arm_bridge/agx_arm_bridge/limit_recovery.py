"""Small, planned limit retreats; never widen limits or resume old jog commands."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.limit_recovery')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import math
import time

RECOVERY_TIMEOUT_S = 5.0
RECOVERY_MARGIN = math.radians(2.)
TRIGGER_MARGIN = math.radians(.25)
MAX_RECOVERY_EXCESS = .002  # Preserve candidate hard admission bound.
MOTION_COMMANDS = {'jog_start','joint_start','saved_pose_move','xyz_move',
                   'workflow_execute','workflow_gripper'}
LIMIT_CHECK_COMMANDS = MOTION_COMMANDS | {'preview','joint_preview','xyz_preview',
                                         'workflow_plan','workflow_gripper_preview','teach_on'}
POLICY = {'priority':'before_normal_motion','target':'nearest_inward_joint_angles',
          'margin_deg':2.,'speed_deg_s':1.,'unchanged_other_joints':True,
          'verify_real_feedback':True,'resume_old_command':False,
          'timeout_s':RECOVERY_TIMEOUT_S,
          'message':'先恢复限位，再允许普通运动；仅调整触及边界的关节，向内留 2° 余量。'}


def retreat_target(actual, limits):
    target = dict(actual)
    touched = False
    for name, (lo, hi) in limits.items():
        q = actual.get(name)
        if q is None or not math.isfinite(q):
            raise ValueError('限位恢复缺少关节反馈：'+name)
        if not math.isfinite(lo) or not math.isfinite(hi) or hi-lo<=2*RECOVERY_MARGIN:
            raise ValueError('关节限位配置无效：'+name)
        if q < lo+TRIGGER_MARGIN:
            target[name] = lo+RECOVERY_MARGIN
            touched = True
        elif q > hi-TRIGGER_MARGIN:
            target[name] = hi-RECOVERY_MARGIN
            touched = True
    return {name:target[name] for name in limits} if touched else None


def validate_retreat_path(trajectory, actual, target, limits=None):
    if limits is None:
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        limits = JOINT_LIMITS
    names = list(trajectory.joint_names)
    if len(names) != 7 or len(set(names)) != 7 or set(names) != set(limits) or not trajectory.points:
        raise ValueError('限位回退轨迹必须包含完整七关节')
    if any(n not in actual or not math.isfinite(actual[n]) or not lo-.002 <= actual[n] <= hi+.002 for n,(lo,hi) in limits.items()):
        raise ValueError("超限量超过自动回退范围")
    expected = retreat_target(actual, limits)
    if expected is None or set(target) != set(limits) or any(abs(target[n]-expected[n]) > .001 for n in limits):
        raise ValueError('限位回退目标与实测向内恢复目标不一致')
    if any(not math.isfinite(target[n]) or not limits[n][0] <= target[n] <= limits[n][1] for n in limits):
        raise ValueError('限位回退终点必须严格位于模型限位内')
    previous = dict(actual)
    for point in trajectory.points:
        if len(point.positions) != 7:
            raise ValueError('限位回退轨迹关节数据不完整')
        for name,q in zip(trajectory.joint_names, point.positions):
            if name not in target or not math.isfinite(q):raise ValueError('限位回退轨迹无效')
            a,b=actual[name],target[name]
            lo,hi = limits[name]
            # The measured excess is an initial condition, not a new limit.
            # Once back inside, no subsequent point may cross outside again.
            if a > hi and (q > min(a, previous[name]) + 1e-9 or q < lo):
                raise ValueError('限位回退轨迹使 '+name+' 的上限超限量增大')
            if a < lo and (q < max(a, previous[name]) - 1e-9 or q > hi):
                raise ValueError('限位回退轨迹使 '+name+' 的下限超限量增大')
            if abs(b-a)<1e-8:
                if abs(q-a)>.0005:raise ValueError('回退路径移动了非限位关节')
            else:
                if not min(a,b)-.0005 <= q <= max(a,b)+.0005:raise ValueError('回退轨迹绕行过大')
                if (q-previous[name])*(1 if b>a else -1)<-.0005:raise ValueError('回退轨迹朝限位外侧移动')
            previous[name]=q


class LimitRecovery:
    def assert_limits_ready(self):
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        if self.joints is None or time.monotonic()-self.joints_at>.8:
            raise ValueError('关节反馈未就绪，不能确认限位恢复状态')
        actual=dict(zip(self.joints.name,self.joints.position))
        target=retreat_target(actual,JOINT_LIMITS)
        if target is not None:
            excess={n:round(math.degrees(max(lo-actual[n],actual[n]-hi,0.)),3)
                    for n,(lo,hi) in JOINT_LIMITS.items()
                    if actual[n]<lo-MAX_RECOVERY_EXCESS or actual[n]>hi+MAX_RECOVERY_EXCESS}
            if excess:
                raise ValueError('关节已超出自动微退范围（超限角度°）'+str(excess)+
                    '；需要故障恢复和现场核验，禁止自动扩大限位或继续原指令')
            changes={n:round(math.degrees(q),3) for n,q in target.items() if abs(q-actual[n])>1e-9}
            self.limit_recovery['nearest_target_deg']=changes
            raise ValueError('需先恢复关节限位，最近恢复角度 '+str(changes)+'；安全条件满足后低速恢复，5 秒超时停止；原指令已拒绝，恢复后请重新点击')
        if self.limit_recovery.get('phase') in ('planning','executing','verifying'):
            raise ValueError('限位恢复进行中，请等待真实反馈确认')

    def init_limit_recovery(self):
        self.limit_recovery={'phase':'idle','message':''}
        self._limit_anchor=None
        self._limit_since=0.
        self._limit_attempted=False
        self._limit_retry_at=0.

    def tick_limit_recovery(self):
        if self.saved_pose_active and self.saved_pose_client=='automatic-limit-retreat':
            # Autonomous recovery is bounded by its trajectory deadline and
            # fresh feedback, not by a previously released browser button.
            self.saved_pose_heartbeat_at=time.monotonic()
            self.limit_recovery.update(phase=self.saved_pose_operation['phase'],message=self.saved_pose_operation.get('message','自动限位回退中'))
            return
        if self.limit_recovery['phase'] in ('planning','executing','verifying'):
            phase=self.saved_pose_operation.get('phase')
            if phase=='done':self.limit_recovery.update(phase='done',message='限位已自动回退；原按键动作已取消，请重新按键')
            elif phase in ('failed','stopped'):
                self.limit_recovery.update(phase='failed',message='自动回退未完成：'+self.saved_pose_operation.get('message','已停止'))
            return
        if self.limit_recovery['phase']=='done':
            self._limit_attempted=False
            self.limit_recovery['phase']='idle'
        if self._limit_attempted or self.enabled_result is not True:return
        if time.monotonic()<getattr(self,'_limit_retry_at',0.):return
        if (self.teach_active or self.teach_pending or self.reseed_required or self.workflow_owner
                or getattr(self,'recovery_active',False) or self.busy or self.hold_active
                or self.arm_action_active or self.gripper_action_active or self.gripper_busy
                or getattr(self,'stop_verifying',False)):
            self._limit_anchor=None;return
        if not getattr(self,'limit_recovery_permitted',lambda:False)():return
        try:
            from agx_arm_bridge.arm_bridge import JOINT_LIMITS
            actual=self._healthy(recovery=True)
            if self.status.ctrl_mode!=1:return
            target=retreat_target(actual,JOINT_LIMITS)
            if target is None:
                self._limit_anchor=None
                return
            if not self.workflow_sample()['execution_ready']:return
            now=time.monotonic()
            if self._limit_anchor is None or any(abs(actual[n]-self._limit_anchor[n])>.0005 for n in target):
                self._limit_anchor=actual;self._limit_since=now;return
            if now-self._limit_since<.35:return
            self._limit_attempted=True
            self.limit_recovery.update(phase='planning',message='优先恢复限位：1°/s 向内回退，含规划及停稳核验最多 5 秒；原指令不续跑',
                nearest_target_deg={n:round(math.degrees(q),3) for n,q in target.items() if abs(q-actual[n])>1e-9})
            self.start_saved_pose({'client':'automatic-limit-retreat','seq':int(now*1000),'speed_deg_s':1.},recovery_target=target)
        except Exception as exc:
            _safety_logger.error('limit_recovery.LimitRecovery.tick_limit_recovery: exception handled (details omitted)')
            # Preflight failures (e.g. a stale feedback sample) must not latch
            # recovery off forever. Recheck health with cooldown and a new
            # stability window. Never retry a motion that was already submitted.
            self._limit_anchor=None
            if self._limit_attempted:
                self.limit_recovery.update(phase='failed',message='自动限位恢复未完成：'+str(exc))
                self.receive({'type':'error','message':self.limit_recovery['message']})
            else:
                self._limit_retry_at=time.monotonic()+1.
                self.limit_recovery.update(phase='waiting',message='自动限位恢复等待安全条件：'+str(exc))
