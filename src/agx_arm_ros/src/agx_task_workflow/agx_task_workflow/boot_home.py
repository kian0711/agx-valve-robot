"""Once per OS boot arm homing, with an explicit completion gate."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.boot_home')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import json
import math
import os
import threading
import time
from pathlib import Path

from agx_studio_common.boot_gate import (CONFIG, STATE, BOOT_ID,
    auto_home_paused_for_can, boot_status, require_boot_home)


class BootHome:
    def __init__(self, web):
        self.web = web
        self.offline_at = None
        self.attempted = False
        self.planning_wait_at = None
        self.lock = threading.Lock()
        self.limit_prepare = None

    def save(self, phase, message, **extra):
        with self.lock:
            STATE.parent.mkdir(parents=True,exist_ok=True)
            state = {'boot_id':BOOT_ID.read_text().strip(),'phase':phase,
                     'message':message,'updated_at':time.time(),**extra}
            temporary = STATE.with_suffix('.tmp')
            temporary.write_text(json.dumps(state,ensure_ascii=False))
            os.chmod(temporary,0o600)
            temporary.replace(STATE)

    def completed(self, message):
        # Persist completion before calling TTS: restarts cannot repeat speech,
        # and a slow or failed audio interface cannot hold the navigation gate.
        self.save('ready',message,voice={'attempted':True,'interface_accepted':None})
        try:
            voice = self.web.bridge.announce_boot_home()
        except Exception as exc:
            _exception_logger.warning('boot_home.BootHome.completed: exception handled (details omitted)')
            voice = {'interface_accepted':False,'message':str(exc)}
        self.save('ready',message,voice={'attempted':True,**voice})

    def tick(self):
        self.web.bridge.cleanup_boot_voice()
        gate = boot_status()
        if gate['phase'] == 'disabled': return
        b = self.web.bridge
        arm = b.arm_status(); t = arm.get('telemetry') or {}
        if not t.get('fresh'):
            if self.offline_at is None: self.offline_at = time.monotonic()
            if gate['phase'] in ('ready','failed','homing') and not b.recovery['active'] and time.monotonic()-self.offline_at >= 5:
                self.save('waiting','机械臂离线，等待重新上电后回位核验')
                self.attempted = False
            return
        self.offline_at = None
        if gate['ready']: return
        recovery = b.recovery
        if recovery['active']:
            self.save('homing','开机回位执行中，暂不允许导航或其他机械臂动作')
            self.attempted = True
            return
        if recovery['phase'] == 'done' and arm.get('travel_ready') and arm.get('execution_ready'):
            self.completed('本次开机回位已核验，后续操作已解锁')
            return
        if auto_home_paused_for_can():
            return
        if self.limit_prepare is not None:
            self._wait_limit_prepare(arm)
            return
        if self.attempted or gate['phase'] in ('failed','homing'):
            message = recovery.get('message') if recovery.get('phase') == 'failed' else gate.get('message')
            self.save('failed',message or '回位中断，请点击恢复机械臂重新核验')
            return
        if t.get('error') or t.get('busy') or t.get('holding') or t.get('controller_active'):
            return
        if self.web.active_job() or self.web.ops.queue_status().get('state') in {'pre_retract','waiting_confirmation','running'} or b.node.workflow.active or b.node.workflow.prepared:
            return
        chassis = b.chassis_state()
        if not chassis.get('connected'):
            self.save('waiting', '机械臂服务可独立运行；底盘未连接，自动回位等待底盘停稳及急停状态确认')
            return
        estop = chassis.get('estop') or {}
        if not estop.get('available') or estop.get('active') or (chassis.get('nav_serial') or {}).get('active'):
            self.save('waiting', '机械臂服务已运行；底盘未停稳或急停状态未通过，暂缓自动回位')
            return
        if self._start_limit_prepare(arm):
            return
        if arm.get('travel_ready') and t.get('moveit') and t.get('arm_jog_ready'):
            b.ensure_arm_ready(_recovery=True)
            verified = b.arm_status()
            if verified.get('travel_ready') and verified.get('execution_ready'):
                self.completed('已核验机械臂处于开机收纳位置，后续操作已解锁')
                return
        limits=arm.get('joint_limits_deg') or {};joints=t.get('joints') or {}
        inside=(len(limits)==7 and all(
            isinstance(joints.get(n),(int,float)) and math.isfinite(joints[n]) and
            math.radians(lo)<=joints[n]<=math.radians(hi)
            for n,(lo,hi) in limits.items()))
        if inside and not t.get('moveit'):
            if self.planning_wait_at is None: self.planning_wait_at=time.monotonic()
            if time.monotonic()-self.planning_wait_at<25:
                self.save('waiting','关节已在限位内，等待规划正常启动，避免重复重启服务')
                return
        else:
            self.planning_wait_at=None
        self.save('homing','正在自动核验并回到开机收纳位置')
        self.attempted = True
        try:
            b.recover_arm()
        except Exception as exc:
            _safety_logger.error('boot_home.BootHome.tick: exception handled (details omitted)')
            self.save('failed','开机回位失败：'+str(exc))

    def _start_limit_prepare(self, arm):
        """Enable only for the existing bounded retreat; never submit a new trajectory."""
        from agx_arm_bridge.limit_recovery import retreat_target, MAX_RECOVERY_EXCESS
        t = arm.get('telemetry') or {}
        limits = arm.get('joint_limits_deg') or {}
        actual = t.get('joints') or {}
        if len(limits) != 7:
            return False  # Original recovery still performs its own admission checks.
        limits = {n:(math.radians(lo),math.radians(hi)) for n,(lo,hi) in limits.items()}
        target = retreat_target(actual, limits)
        if target is None:
            return False
        if any(not lo-MAX_RECOVERY_EXCESS <= actual[n] <= hi+MAX_RECOVERY_EXCESS
               for n,(lo,hi) in limits.items()):
            self.save('failed','超限量超过自动回退范围，请现场恢复后重试')
            self.attempted = True
            return True
        if (not t.get('fresh') or t.get('error') or t.get('stop_pending')
                or arm.get('control_mode') != 1 or not arm.get('control_mode_fresh')
                or not t.get('moveit') or not t.get('arm_jog_ready')
                or not arm.get('enable_service') or arm.get('teach_active')
                or arm.get('teach_pending') or arm.get('reseed_required')):
            return True
        if (arm.get('limit_recovery') or {}).get('phase') in ('failed','stopped'):
            self.save('failed','限位恢复已失败或停止，请现场检查后重新发起')
            self.attempted = True
            return True
        self.limit_prepare = {'since':time.monotonic(),
                              'serial':arm.get('enable_result_serial',0),
                              'enabled':arm.get('enabled_result') is True}
        self.save('homing','开机准备：确认使能后等待现有限位回退，尚未启动回初始位置')
        try:
            if not self.limit_prepare['enabled']:
                self.web.bridge.node.arm.submit({'cmd':'enable','client':'dog_ops_recovery'})
        except Exception:
            _safety_logger.error('boot_home.limit_prepare: preparation failed; no return started (details omitted)')
            self.limit_prepare = None
            self.attempted = True
            self.save('failed','开机限位恢复准备失败；未启动回初始位置')
            raise
        return True

    def _wait_limit_prepare(self, arm):
        b = self.web.bridge
        t = arm.get('telemetry') or {}
        phase = (arm.get('limit_recovery') or {}).get('phase')
        state = b.chassis_state()
        estop = state.get('estop') or {}
        unsafe = (not t.get('fresh') or t.get('error') or t.get('stop_pending')
                  or not state.get('connected') or not estop.get('available') or estop.get('active')
                  or (state.get('nav_serial') or {}).get('active')
                  or arm.get('teach_active') or arm.get('teach_pending') or arm.get('reseed_required'))
        elapsed = time.monotonic()-self.limit_prepare['since']
        ack = arm.get('enable_result_serial',0)>self.limit_prepare['serial']
        if ack and arm.get('enabled_result') is True:
            self.limit_prepare['enabled'] = True
        failed = (unsafe or phase in ('failed','stopped')
                  or (ack and arm.get('enabled_result') is not True)
                  or (self.limit_prepare['enabled'] and arm.get('enabled_result') is not True)
                  or (not self.limit_prepare['enabled'] and elapsed>8) or elapsed>15)
        if failed:
            self.limit_prepare = None
            self.attempted = True
            self.save('failed','开机限位准备中断或超时；未启动回初始位置，请现场检查')
            b.node.arm.submit({'cmd':'stop'})
            return
        if not self.limit_prepare['enabled'] or phase in ('planning','executing','verifying'):
            return
        try:
            b.node.arm.assert_limits_ready()
        except ValueError:
            return
        self.limit_prepare = None
        self.attempted = False
        self.save('waiting','限位恢复已确认，下一步按原流程回初始位置')

    def run(self):
        while not self.web._worker_stop.wait(1):
            try:
                self.tick()
            except Exception:
                # Connection/readiness failures retry without sending motion.
                _exception_logger.warning('boot_home.BootHome.run: exception handled (details omitted)')
                pass
