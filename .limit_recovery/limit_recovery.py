"""Small, planned limit retreats; never widen limits or resume old jog commands."""
import math
import time


def retreat_target(actual, limits):
    target = dict(actual)
    touched = False
    for name, (lo, hi) in limits.items():
        q = actual.get(name)
        if q is None or not math.isfinite(q):
            raise ValueError('限位恢复缺少关节反馈：'+name)
        # Keep the bridge's existing measured-start tolerance unchanged.
        if not lo-.002 <= q <= hi+.002:
            raise ValueError('超限量超过自动回退范围：'+name)
        if q < lo+math.radians(.25):
            target[name] = lo+math.radians(1.)
            touched = True
        elif q > hi-math.radians(.25):
            target[name] = hi-math.radians(1.)
            touched = True
    return {name:target[name] for name in limits} if touched else None


def validate_retreat_path(trajectory, actual, target):
    previous = dict(actual)
    for point in trajectory.points:
        for name,q in zip(trajectory.joint_names, point.positions):
            if name not in target or not math.isfinite(q):raise ValueError('限位回退轨迹无效')
            a,b=actual[name],target[name]
            if abs(b-a)<1e-8:
                if abs(q-a)>.0005:raise ValueError('回退路径移动了非限位关节')
            else:
                if not min(a,b)-.0005 <= q <= max(a,b)+.0005:raise ValueError('回退轨迹绕行过大')
                if (q-previous[name])*(1 if b>a else -1)<-.0005:raise ValueError('回退轨迹朝限位外侧移动')
            previous[name]=q


class LimitRecovery:
    def init_limit_recovery(self):
        self.limit_recovery={'phase':'idle','message':''}
        self._limit_anchor=None
        self._limit_since=0.
        self._limit_attempted=False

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
        if self._limit_attempted or self.enabled_result is not True:return
        if (self.teach_active or self.teach_pending or self.reseed_required or self.workflow_owner
                or getattr(self,'recovery_active',False) or self.busy or self.hold_active
                or self.arm_action_active or self.gripper_action_active or self.gripper_busy
                or getattr(self,'stop_verifying',False)):
            self._limit_anchor=None;return
        if not getattr(self,'limit_recovery_permitted',lambda:False)():return
        try:
            from .arm_bridge import JOINT_LIMITS
            actual=self._healthy()
            if self.status.ctrl_mode!=1:return
            target=retreat_target(actual,JOINT_LIMITS)
            if target is None:
                self._limit_anchor=None
                return
            if not self.workflow_sample()['execution_ready']:return
            now=time.monotonic()
            if self._limit_anchor is None or any(abs(actual[n]-self._limit_anchor[n])>.0005 for n in target):
                self._limit_anchor=actual;self._limit_since=now;return
            if now-self._limit_since<1.:return
            self._limit_attempted=True
            self.limit_recovery.update(phase='planning',message='检测到关节限位，正在规划低速向内回退')
            self.start_saved_pose({'client':'automatic-limit-retreat','seq':int(now*1000),'speed_deg_s':1.},recovery_target=target)
        except Exception as exc:
            self._limit_attempted=True
            self.limit_recovery.update(phase='failed',message='自动限位恢复未执行：'+str(exc))
            self.receive({'type':'error','message':self.limit_recovery['message']})
