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
        self.jog_prepare = None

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
        # Only an explicitly commissioned site target may follow stow homing.
        try:
            config = json.loads(CONFIG.read_text())
            pose_id = config.get('startup_jog_pose_id')
            if not pose_id:
                self._completed(message)
                return
            if auto_home_paused_for_can():
                return
            from agx_arm_bridge.saved_pose import select_pose
            from agx_arm_bridge.arm_bridge import JOINT_LIMITS
            _, _, target = select_pose({'pose_id': pose_id}, JOINT_LIMITS)
            expected = config.get('startup_jog_target')
            if (not isinstance(expected, dict) or set(expected) != set(target)
                    or any(type(expected[k]) not in (int, float)
                           or not math.isfinite(expected[k])
                           or abs(expected[k]-target[k]) > 1e-6 for k in target)):
                raise ValueError('开机点动准备位已变化，需重新核验后才能自动展开')
            arm = self.web.bridge.arm_status()
            t = arm.get('telemetry') or {}
            if (not arm.get('travel_ready') or not arm.get('execution_ready')
                    or not t.get('fresh') or t.get('error')
                    or (t.get('gripper') or {}).get('fault')
                    or any(t.get(k) for k in ('busy','holding','controller_active','stop_pending'))):
                raise ValueError('开机收纳位置或控制状态尚未通过核验')
            seq = time.monotonic_ns()
            self.jog_prepare = {'pose_id': pose_id, 'target': dict(target), 'seq': seq}
            self.save('preparing_jog','开机回位已核验，正在低速展开腕部；停稳后解锁控制',
                      startup_jog_pose_id=pose_id)
            self.web.bridge.recover_arm(speed_deg_s=4., pose_id=pose_id,
                                        client='boot-jog-ready', seq=seq,
                                        return_only=True)
        except Exception as exc:
            self.jog_prepare = None
            self.save('failed','开机点动准备失败：'+str(exc), startup_jog_failed=True)

    def _wait_jog_prepare(self, arm):
        task = self.jog_prepare
        if task is None:
            self.save('failed','开机展开过程被中断，请现场核验后恢复；不会自动重复运动', startup_jog_failed=True)
            return
        recovery = self.web.bridge.recovery
        if recovery.get('active'):
            if task.get('verify_only'):
                self.jog_prepare = None
                self.save('failed', '原位核验期间出现其他恢复操作', startup_jog_failed=True)
            return
        t = arm.get('telemetry') or {}
        actual = t.get('joints') or {}
        velocity = t.get('velocity')
        settled = (isinstance(velocity, list) and len(velocity) in (7,8)
                   and all(type(v) in (int,float) and math.isfinite(v) and abs(v)<.01 for v in velocity))
        reached = all(type(actual.get(k)) in (int,float) and math.isfinite(actual[k])
                      and abs(actual[k]-v)<=math.radians(.15) for k,v in task['target'].items())
        # Only observe the completed return. Never submit a second movement.
        now = time.monotonic()
        started = task.setdefault('checking_since', now)
        interrupted = False
        if task.get('verify_only'):
            chassis = self.web.bridge.chassis_state()
            estop = chassis.get('estop') or {}
            interrupted = (recovery.get('phase') != 'idle' or not chassis.get('connected')
                           or not estop.get('available') or estop.get('active')
                           or (chassis.get('nav_serial') or {}).get('active')
                           or t.get('arm_status') != 0 or not arm.get('joint_ready'))
        if interrupted:
            reason = '原位核验期间控制状态发生变化'
        elif not task.get('verify_only') and (
                recovery.get('phase') != 'done' or recovery.get('pose_id') != task['pose_id']
                or recovery.get('client') != 'boot-jog-ready' or recovery.get('seq') != task['seq']):
            reason = '回位任务未确认到达指定准备位'
        elif not t.get('fresh') or t.get('error') or t.get('arm_status', 0) != 0:
            reason = '机械臂反馈过期或驱动异常'
        elif (t.get('gripper') or {}).get('fault'):
            reason = '夹爪报告故障'
        elif auto_home_paused_for_can():
            reason = 'CAN 通信或维护检查未通过'
        elif any(t.get(k) for k in ('busy','holding','controller_active','stop_pending')):
            reason = '运动控制仍占用或尚未确认停止'
        elif not reached:
            reason = '关节位置与准备位偏差超过 0.15° 或反馈不完整'
        elif not arm.get('execution_ready'):
            # Only wait for planning to catch up on an otherwise healthy,
            # completed return. Do not reuse earlier quiet data or issue motion.
            if (not task.get('verify_only') and now - started < 8.
                    and arm.get('control_mode_fresh') and arm.get('control_mode') == 1
                    and arm.get('enabled_result') is True and arm.get('joint_ready')
                    and t.get('arm_status') == 0 and t.get('moveit')
                    and not t.get('arm_jog_ready') and not arm.get('reseed_required')
                    and not arm.get('teach_active') and not arm.get('teach_pending')
                    and (arm.get('limit_recovery') or {}).get('phase') in ('idle','done')):
                task.pop('window', None)
                return
            reason = '执行条件未就绪：' + str(arm.get('planning_reason') or '请核对使能、控制模式及规划状态')[:120]
        elif now - started >= 8.:
            reason = '8 秒内未确认七关节停稳'
        else:
            # Reject drift even when individual velocity samples read zero.
            # Velocity readings can spike at standstill. Keep the original
            # speed threshold on both the first and last quiet observations.
            if now - task.get('last_sample', now) > .5:
                task.pop('window', None)
            task['last_sample'] = now
            window = task.setdefault('window', {
                'low': dict(actual), 'high': dict(actual), 'quiet_since': None, 'count': 0})
            for joint in task['target']:
                window['low'][joint] = min(window['low'][joint], actual[joint])
                window['high'][joint] = max(window['high'][joint], actual[joint])
                if window['high'][joint] - window['low'][joint] > math.radians(.03):
                    task.pop('window')
                    return
            window['count'] += 1
            if not settled:
                return
            if window['quiet_since'] is None:
                window['quiet_since'] = now
                return
            if now - window['quiet_since'] < .6 or window['count'] < 5:
                return
            self.jog_prepare = None
            self._completed('开机回位及腕部展开已核验，XYZ/RPY 控制已就绪')
            return
        self.jog_prepare = None
        self.save('failed', '开机展开核验失败：' + reason + '；不会自动重试', startup_jog_failed=True)

    def _completed(self, message):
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
        if gate['phase'] == 'preparing_jog':
            # Read the final snapshot *after* observing completion. Otherwise
            # a transition during arm_status() can verify a still-moving sample.
            if (self.jog_prepare and not self.jog_prepare.get('verify_only')
                    and b.recovery.get('active')):
                return
            self._wait_jog_prepare(b.arm_status())
            return
        arm = b.arm_status(); t = arm.get('telemetry') or {}
        if gate.get('alignment_failed') and not b.recovery['active']:
            # Driver startup/offline transitions cannot acknowledge a refused SDK step.
            return
        if not t.get('fresh'):
            if self.offline_at is None: self.offline_at = time.monotonic()
            if gate['phase'] in ('ready','failed','homing') and not b.recovery['active'] and time.monotonic()-self.offline_at >= 5:
                self.save('waiting','机械臂离线，等待重新上电后回位核验')
                self.attempted = False
            return
        self.offline_at = None
        if gate['ready']: return
        recovery = b.recovery
        if gate.get('startup_jog_failed') and not recovery['active']:
            # Only an explicitly started recovery may clear a failed boot unfold.
            return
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
            if gate['phase'] != 'failed' or (message and message != gate.get('message')):
                self.save('failed',message or '回位中断，请点击恢复机械臂重新核验')
            return
        if t.get('error') or t.get('busy') or t.get('holding') or t.get('controller_active'):
            return
        if self.web.active_job() or self.web.ops.queue_status().get('state') in {'pre_retract','waiting_confirmation','running'} or b.node.workflow.active or b.node.workflow.prepared:
            return
        handoff = {}
        if 'aligned_rad' in gate:
            # Preserve the SDK snapshot while waiting for chassis and MoveIt.
            handoff['aligned_rad'] = gate['aligned_rad']
            handoff['verify_ready_only'] = gate.get('verify_ready_only') is True
        chassis = b.chassis_state()
        if not chassis.get('connected'):
            self.save('waiting', '机械臂服务可独立运行；底盘未连接，自动回位等待底盘停稳及急停状态确认', **handoff)
            return
        estop = chassis.get('estop') or {}
        if not estop.get('available') or estop.get('active') or (chassis.get('nav_serial') or {}).get('active'):
            self.save('waiting', '机械臂服务已运行；底盘未停稳或急停状态未通过，暂缓自动回位', **handoff)
            return
        if handoff:
            if t.get('arm_status') is None or t.get('stop_pending'):
                return
            expected = handoff['aligned_rad']
            joints = t.get('joints') or {}
            def finite(v):
                return type(v) in (int, float) and math.isfinite(v)
            if (t['arm_status'] != 0 or not isinstance(expected, list) or len(expected) != 7
                    or not all(finite(v) and finite(joints.get(f'joint{i}'))
                               and abs(joints[f'joint{i}'] - v) <= math.radians(.15)
                               for i, v in enumerate(expected, 1))):
                self.attempted = True
                self.save('failed', '退限后七轴反馈与开机核验结果不一致，已停止自动回位',
                          alignment_failed=True)
                return
            if handoff['verify_ready_only']:
                self._verify_existing_pose(arm)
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
                self.save('waiting','关节已在限位内，等待规划正常启动，避免重复重启服务', **handoff)
                return
        else:
            self.planning_wait_at=None
        self.save('homing','正在自动核验并回到开机收纳位置')
        self.attempted = True
        try:
            b.recover_arm(speed_deg_s=4.)
        except Exception as exc:
            _safety_logger.error('boot_home.BootHome.tick: exception handled (details omitted)')
            self.save('failed','开机回位失败：'+str(exc))

    def _verify_existing_pose(self, arm):
        # The SDK found the arm at the commissioned pose. Never fall back
        # to a stow/unfold cycle if the pose or the feedback changes.
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        from agx_arm_bridge.operator_poses import load_control_initial
        t = arm['telemetry']
        if not (t.get('moveit') and t.get('arm_jog_ready') and arm.get('joint_ready')
                and arm.get('enable_service') and arm.get('control_mode') == 1):
            return
        try:
            target = load_control_initial(limits=JOINT_LIMITS, config_path=CONFIG)
            if (self.web.bridge.recovery.get('phase') != 'idle'
                    or any(abs(t['joints'][n] - q) > math.radians(.15) for n, q in target.items())):
                raise ValueError('开机初始位与实时位置不一致')
            self.web.bridge.ensure_arm_ready(_recovery=True)
            self.jog_prepare = {'target': target, 'verify_only': True}
            self.save('preparing_jog', '已在开机初始位，正在核验停稳状态')
        except Exception:
            self.jog_prepare = None
            self.save('failed', '开机初始位原位核验失败，请检查关节反馈及使能状态',
                      startup_jog_failed=True)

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
        outside = {n: round(math.degrees(max(lo-actual[n], actual[n]-hi)), 2)
                   for n,(lo,hi) in limits.items()
                   if not lo-MAX_RECOVERY_EXCESS <= actual[n] <= hi+MAX_RECOVERY_EXCESS}
        if outside:
            detail = '、'.join(f'{n.replace("joint", "J")} 超 {d:.2f}°' for n,d in outside.items())
            self.save('failed', f'回位未启动，{detail}，超出自动微退范围，需受控恢复',
                      excess_deg=outside)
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
        while True:
            # Poll the in-memory task flag, without fetching full snapshots
            # while the wrist is unfolding.
            if self.web._worker_stop.wait(.12 if self.jog_prepare is not None else 1.):
                return
            try:
                self.tick()
            except Exception:
                # Connection/readiness failures retry without sending motion.
                _exception_logger.warning('boot_home.BootHome.run: exception handled (details omitted)')
                pass
