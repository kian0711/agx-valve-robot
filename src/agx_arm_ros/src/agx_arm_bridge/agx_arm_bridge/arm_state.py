"""Read-only arm state and readiness projection; no transport ownership."""
import logging
import math
import time
from agx_arm_bridge import arm_bridge
from agx_arm_bridge.snapshot_diagnostics import snapshot_boundary
from agx_studio_common.boot_gate import boot_status

_safety_logger = logging.getLogger('valve_detector.safety.agx_arm_bridge.arm_state')

@snapshot_boundary
def snapshot(self, *, jog_only=False):
    fresh = time.monotonic()-self.tcp_at < .8 and time.monotonic()-self.joints_at < .8
    reason = ''
    try:
        if getattr(self, 'stop_verifying', False):
            raise ValueError('停止尚未确认，请等待停稳；仍移动请使用实体急停')
        if self.teach_active or self.teach_pending:
            raise ValueError('拖动示教中，请先退出示教')
        if getattr(self, 'planning_sync_pending', False):
            raise ValueError('规划控制器正在对齐，请等待完成')
        self._healthy()
        if self.reseed_required:
            from agx_arm_bridge.planning_recovery import recovery_message
            raise ValueError(recovery_message())
        if not self.continuous_ready():
            from agx_arm_bridge.planning_recovery import recovery_message
            reason = recovery_message(default='连续点动服务未就绪')
    except Exception as exc:
        from agx_arm_bridge.snapshot_diagnostics import log_snapshot_exception
        log_snapshot_exception(self, exc, _safety_logger)
        reason = str(exc)
    if self.teach_recovering and not reason:
        self.teach_recovering = False
    elif self.teach_recovering and not self.teach_active:
        reason = '恢复微调中：' + reason
    segments = None if jog_only else self.geometry()
    display = dict(self.telemetry, fresh=fresh, arm_status=self.status.arm_status if self.status is not None and time.monotonic()-self.status_at<.8 else None)
    if self.teach_active:
        display.update(joints=self.leader_angles, p=None, q=None, fresh=False)
    mode_fresh = self.status is not None and time.monotonic()-self.status_at < .8
    mode = self.status.ctrl_mode if mode_fresh else None
    cartesian_reason = reason
    if fresh and not self.teach_active and not self.teach_pending and self.status is not None and self.status.arm_status==0:
        actual = dict(zip(self.joints.name, self.joints.position)) if self.joints else {}
        outside = []
        for name, (lo, hi) in arm_bridge.JOINT_LIMITS.items():
            q = actual.get(name)
            if q is None or not math.isfinite(q):
                outside.append(name+' 反馈无效')
            elif not lo <= q <= hi:
                outside.append(f'{name}={math.degrees(q):.3f}°（范围 {math.degrees(lo):.3f}°～{math.degrees(hi):.3f}°）')
        if outside:
            cartesian_reason = '末端控制起点超限：'+'；'.join(outside)+'。需先恢复到有效姿态'
    aligned, alignment_reason = self._arm_jog_alignment()
    planning_reason = cartesian_reason or (alignment_reason if not aligned else '')
    home = boot_status()
    jog_reason = cartesian_reason
    if not home['ready']:
        jog_reason = '开机回位未完成：'+home['message']+'；请先点击“一键机械臂回初始位置”'
    if jog_only:
        return _jog_snapshot(self, display, home, mode, mode_fresh, jog_reason)
    vector = getattr(self, 'joystick_vector', None)
    session_state = 'idle'
    if getattr(self, 'stop_verifying', False):
        session_state = 'stopping'
    elif getattr(self, 'hold_active', False):
        if getattr(self, 'continuous_starting', False):
            session_state = 'starting'
        elif getattr(self, 'continuous_active', False):
            session_state = 'active'
    session = dict(client=getattr(self, 'owner', None), seq=getattr(self, 'hold_seq', None),
                   space=vector[0] if vector else None, state=session_state)
    return {'telemetry': display, 'event': self.event, 'jog_session': session,
            'effector_type': self.effector_type,
            'gripper_installed': self.effector_type == 'agx_gripper',
            'boot_home': home, 'planning_reason': planning_reason,
            'limit_recovery': dict(self.limit_recovery),
            'last_jog_stop': self.last_jog_stop,
            'saved_pose': dict(self.saved_pose_operation,active=self.saved_pose_active),
            'xyz_operation':dict(self.xyz_operation),
            'control_mode': mode, 'control_mode_fresh': mode_fresh,
            'teach_result_serial': self.teach_result_serial, 'teach_result_ok': self.teach_result_ok,
            'enable_result_serial': self.enable_result_serial,
            'execution_ready': not planning_reason and self.limit_recovery.get('phase') not in ('planning','executing','verifying') and mode_fresh and mode == 1 and self.enabled_result is True
                               and self.execute_action.server_is_ready(),
            'teach_active': self.teach_active, 'teach_pending': self.teach_pending,
            'teach_service': self.teach_client.service_is_ready(),
            'reseed_required': self.reseed_required,
            'teach_recovering': self.teach_recovering,
            'joint_limits_deg': {k:[math.degrees(lo),math.degrees(hi)] for k,(lo,hi) in arm_bridge.JOINT_LIMITS.items()},
            'joint_ready': not reason,
            'continuous': True, 'servo_status': self.servo_status,
            'servo_driver_active': self.servo_driver_active, 'servo_driver_message':self.servo_driver_message,
            'continuous_report':self.continuous_report,
            'driver_report':self.driver_report,
            'enable_service': self.enable_client.service_is_ready(),
            'enabled_result': self.enabled_result, 'segments': segments,
            'transforms': self.link_transforms, 'model_source': self.model_source,
            'model_error': self.model_error, 'jog_ready': not jog_reason, 'jog_reason': jog_reason}


def _jog_snapshot(self, display, home, mode, mode_fresh, jog_reason):
    """Small control projection, independent of full display/session reports."""
    vector = getattr(self, 'joystick_vector', None)
    session_state = 'idle'
    if getattr(self, 'stop_verifying', False):
        session_state = 'stopping'
    elif getattr(self, 'hold_active', False):
        if getattr(self, 'continuous_starting', False):
            session_state = 'starting'
        elif getattr(self, 'continuous_active', False):
            session_state = 'active'
    session = dict(client=getattr(self, 'owner', None), seq=getattr(self, 'hold_seq', None),
                   space=vector[0] if vector else None, state=session_state)
    return {'telemetry': {k:display.get(k) for k in
                         ('fresh','error','arm_status','stop_pending')},
            'event': self.event, 'jog_session': session,
            'boot_home': home, 'control_mode': mode,
            'control_mode_fresh': mode_fresh,
            'jog_ready': not jog_reason, 'jog_reason': jog_reason}
