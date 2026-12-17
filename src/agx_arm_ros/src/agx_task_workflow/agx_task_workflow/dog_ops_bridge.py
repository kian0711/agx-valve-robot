"""Adapter from the mobile workflow to the running AGX Web node.

All chassis motion uses the existing ChassisWeb/hrsnav path. No other robot SDK
is used here. This module does not start motion during import or construction.
"""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.dog_ops_bridge')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)

import json
import math
from agx_arm_bridge.motion_speed import positive_speed
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from agx_task_workflow.point_valve_task import PointValveTask
from agx_chassis_bridge.chassis_web import business
from agx_task_workflow.boot_home import boot_status, require_boot_home


class DogOpsBridge:
    def __init__(self, node):
        self.node = node
        self.point_valve = PointValveTask(self)
        self._battery_value = None
        self._battery_at = 0.
        self._battery_lock = threading.Lock()
        self._heartbeat_stop = threading.Event()
        self._heartbeat_thread = None
        self._arm_seq = 0
        self._retract_process = None
        self._recovery_lock = threading.Lock()
        self._prepare_lock = threading.Lock()
        self._recovery_cancel = threading.Event()
        self.recovery = {'active': False, 'phase': 'idle', 'message': '尚未执行恢复'}
        self._recovery_cancelled={}
        self.node.arm.recovery_stop = self._recovery_cancel.set

    def ensure_arm_ready(self, *, _recovery=False):
        """Obtain a real enable ACK after Web restarts, only on task requests."""
        with self._prepare_lock:
            self.node.arm.assert_limits_ready()
            if self.recovery['active'] and not _recovery:
                raise ValueError('机械臂正在恢复')
            state = self.chassis_state(include_battery=False)
            estop = state.get('estop') or {}
            if not state.get('connected') or not estop.get('available') or estop.get('active') or (state.get('nav_serial') or {}).get('active'):
                raise ValueError('底盘连接、导航或急停状态不允许使能机械臂')
            s = self.arm_status()
            t = s.get('telemetry') or {}
            if not t.get('fresh') or s.get('fault_code') or t.get('busy') or t.get('holding') or t.get('controller_active'):
                raise ValueError('机械臂反馈异常或动作尚未停止')
            if s.get('execution_ready'):
                return s
            if s.get('control_mode') != 1 or not s.get('joint_ready') or not s.get('enable_service') or not t.get('moveit') or not t.get('arm_jog_ready') or s.get('teach_active') or s.get('teach_pending') or s.get('reseed_required'):
                raise ValueError(s.get('jog_reason') or t.get('arm_jog_reason') or '机械臂规划控制未就绪，请先恢复机械臂')
            serial = s.get('enable_result_serial', 0)
            self.node.arm.submit({'cmd': 'enable', 'client': 'dog_ops_recovery' if _recovery else 'dog_ops'})
            deadline = time.monotonic()+8
            while time.monotonic()<deadline:
                s = self.arm_status()
                if s.get('enable_result_serial', 0)>serial:
                    if s.get('enabled_result') is not True:
                        raise ValueError((s.get('event') or {}).get('message') or '机械臂使能接口拒绝请求')
                    if s.get('execution_ready'):
                        return s
                time.sleep(.1)
            raise ValueError('机械臂使能确认或执行就绪超时，任务未开始')

    @staticmethod
    def _check_stow_gripper(t):
        g = t.get('gripper') or {}
        if (not g.get('fresh') or g.get('fault') or g.get('stall_protected')
                or g.get('busy') or g.get('stream_owner') or g.get('grasp_holding')):
            raise ValueError('夹爪反馈异常、占用或夹持中，请确认空载后再收纳')

    @classmethod
    def _stow_still(cls, status, target):
        t = status.get('telemetry') or {}
        actual = t.get('joints') or {}
        velocity = t.get('velocity') or []
        try:
            cls._check_stow_gripper(t)
        except ValueError:
            return False
        return bool(status.get('travel_ready') and status.get('execution_ready')
                    and not status.get('fault_code') and t.get('fresh') and t.get('arm_status') == 0
                    and not any(t.get(k) for k in ('error', 'busy', 'holding', 'stop_pending', 'controller_active'))
                    and target and len(target) == 7 and len(velocity) == len(actual)
                    and set(actual) in (set(target), set(target) | {'gripper'})
                    and all(isinstance(v, (int, float)) and abs(v) <= .01 for v in velocity)
                    and all(isinstance(actual.get(k), (int, float))
                            and abs(actual[k] - q) <= math.radians(.15) for k, q in target.items()))

    def _finish_stow(self, target):
        # Keep ownership until measured standstill, including the no-motion path.
        self.recovery.update(phase='settling', message='正在核验收纳位置和七轴速度，请保持供电')
        deadline = time.monotonic() + 5.
        since = previous = None
        while time.monotonic() < deadline:
            self._check_recovery_session()
            chassis = self.chassis_state(include_battery=False)
            estop = chassis.get('estop') or {}
            if (not chassis.get('connected') or not estop.get('available') or estop.get('active')
                    or (chassis.get('nav_serial') or {}).get('active')):
                raise ValueError('底盘连接、导航或急停状态变化，收纳未确认')
            status = self.arm_status()
            still = self._stow_still(status, target)
            now = time.monotonic()
            self._check_recovery_session()
            if self._recovery_cancel.is_set():
                raise ValueError('收纳已取消')
            if now >= deadline:
                break
            if previous is not None and now - previous > .4:
                since = None
            previous = now
            if not still:
                since = None
            elif since is None:
                since = now
            elif now - since >= .8:
                self.recovery.update(phase='done', message='收纳已停稳，请现场核对支撑后按厂家流程关机')
                return
            if self._recovery_cancel.wait(.1):
                raise ValueError('收纳已取消')
        raise ValueError('未确认收纳停稳，请保持供电并检查关节、夹爪和通信')

    def recovery_status(self):
        status = self.arm_status()
        t = status.get('telemetry') or {}
        reasons = []
        if not t.get('fresh'):
            reasons.append('机械臂反馈过期')
        if status.get('fault_code'):
            reasons.append('机械臂故障码 '+str(status['fault_code']))
        if not status.get('travel_ready'):
            reasons.append('机械臂未回开机行走收纳位置')
        if not status.get('execution_ready'):
            reasons.append(status.get('jog_reason') or t.get('arm_jog_reason') or
                           ('机械臂尚未取得使能确认，开始任务时自动确认' if status.get('enabled_result') is not True else '机械臂规划执行未就绪'))
        gate = boot_status()
        if not gate['ready']: reasons.append(gate['message'])
        target=getattr(self,'_recovery_target',None)
        actual=t.get('joints') or {}
        reached=bool(target and t.get('fresh') and all(k in actual and abs(actual[k]-v)<=math.radians(.15) for k,v in target.items()))
        result=dict(self.recovery)
        if result.get('phase')=='done' and target and not reached:
            result['message']='上次回位已完成；当前已离开目标位置或反馈过期'
        if result.get('pose_id') == 'stow':
            result['stow_verified'] = (result.get('phase') == 'done' and not result.get('active')
                                       and self._stow_still(status, target))
            if result.get('phase') == 'done' and not result['stow_verified']:
                result['message'] = '当前收纳停稳未确认，请保持供电并检查状态'
        return {**result, 'target_reached':reached, 'boot_home':gate, 'travel_ready': status.get('travel_ready'),
                'execution_ready': status.get('execution_ready'), 'alarms': reasons}

    def recover_arm(self, speed_deg_s=9., pose_id='initial', client=None, seq=None, *, distance_mm=None, return_only=False, align_only=False):
        from agx_studio_common.speed_limits import requested_speed
        from agx_arm_bridge.wrist_rotation import RETIRED_ROTATIONS, RETIRED_MESSAGE
        if pose_id in RETIRED_ROTATIONS:raise ValueError(RETIRED_MESSAGE)
        speed_deg_s=requested_speed(speed_deg_s)
        from agx_arm_bridge.saved_pose import select_pose
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        from agx_arm_bridge.relative_shortcuts import SHORTCUTS
        if pose_id in SHORTCUTS:
            if not return_only or align_only:
                raise ValueError('相对动作只能由已确认的手动会话执行')
            from agx_studio_common.boot_gate import require_boot_home
            require_boot_home()
            pose_name,target=SHORTCUTS[pose_id],None
            if pose_id in ('relative_base_x','relative_base_x_back'):
                from agx_arm_bridge.relative_shortcuts import validate_distance
                distance_mm=validate_distance(distance_mm)
                direction='−' if pose_id=='relative_base_x_back' else '+'
                pose_name=f'沿底座 X 轴 {direction}{distance_mm:g} mm'
            from agx_arm_bridge.relative_shortcuts import shortcut_speed
            speed_deg_s = shortcut_speed(pose_id, client, speed_deg_s)
        else:
            pose_id,pose_name,target=select_pose({'pose_id':pose_id},JOINT_LIMITS)
        if client is not None and (not isinstance(client,str) or not 1<=len(client)<=100 or isinstance(seq,bool) or not isinstance(seq,int) or seq<0):
            raise ValueError('恢复会话无效')
        if pose_id == 'stow':
            if not return_only or align_only or not boot_status().get('ready'):
                raise ValueError('关机前收纳需完成开机核验并由操作员确认')
            speed_deg_s = min(speed_deg_s, 4.)
        if return_only and client is None:
            raise ValueError('回位请求缺少会话')
        if align_only:
            # Preflight with the same bounded SDK preparation algorithm; do not
            # admit ordinary motion from an out-of-model start.
            from agx_task_workflow.oneshot_worker import legacy_startup
            from agx_studio_common import paths
            from pyAgxArm import create_agx_arm_config, resolve_firmware_profile
            snapshot = self.arm_status(); telemetry = snapshot.get('telemetry') or {}
            if (not telemetry.get('fresh') or telemetry.get('error') or telemetry.get('stop_pending')
                    or telemetry.get('arm_status') not in (0, 6)
                    or snapshot.get('teach_active') or snapshot.get('teach_pending')):
                raise ValueError('受控对齐需新鲜反馈、停止确认并退出示教')
            module = legacy_startup(paths.autostart_path('startup.py'))
            saved, home = module.load_target()
            config = create_agx_arm_config(robot='nero', comm='can', channel='can0',
                firmeware_version=resolve_firmware_profile('nero',saved['firmware']))
            actual = [telemetry.get('joints',{}).get(n) for n in JOINT_LIMITS]
            if not all(isinstance(q,(int,float)) and math.isfinite(q) for q in actual):
                raise ValueError('缺少完整七关节反馈')
            module.preparation_target(actual,home,JOINT_LIMITS,config['joint_limits'])
        else:
            self.node.arm.assert_limits_ready()
        with self._recovery_lock:
            if client is not None and seq<=self._recovery_cancelled.get(client,-1):
                raise ValueError('本次恢复已取消，请重新点击')
            if self.recovery['active']:
                raise ValueError('机械臂恢复正在执行')
            state = self.chassis_state(include_battery=False)
            if not state.get('connected'):
                from agx_task_workflow.boot_home import CONFIG
                from agx_studio_common.credentials import read_chassis_credentials
                try:
                    config = read_chassis_credentials(CONFIG)
                    self.login(config['username'], config['password'])
                    state = self.chassis_state(include_battery=False)
                except Exception as exc:
                    _safety_logger.error('manual recovery chassis reconnect failed')
                    raise ValueError('底盘自动连接失败，请检查凭据与连接状态') from exc
            if not state.get('connected'):
                raise ValueError('底盘自动连接后仍未获得连接状态')
            estop = state.get('estop') or {}
            if not estop.get('available'):
                raise ValueError('底盘急停状态不可用，不能恢复机械臂')
            if estop.get('active'):
                raise ValueError('底盘急停已触发，不能恢复机械臂')
            if (state.get('nav_serial') or {}).get('active'):
                raise ValueError('请先停止底盘导航')
            arm = self.arm_status()
            t = arm.get('telemetry') or {}
            if pose_id == 'stow':
                self._check_stow_gripper(t)
            waiting_stop = return_only and t.get('stop_pending')
            if (not t.get('fresh') or t.get('error') or t.get('holding')
                    or ((t.get('busy') or t.get('controller_active')) and not waiting_stop)
                    or (self._retract_process and self._retract_process.poll() is None)):
                raise ValueError('机械臂反馈异常或动作仍在运行，不能恢复')
            if (align_only and not arm.get('execution_ready') and arm.get('control_mode')==1
                    and arm.get('joint_ready') and t.get('moveit') and t.get('arm_jog_ready')
                    and not arm.get('teach_active') and not arm.get('teach_pending') and not arm.get('reseed_required')):
                try:
                    self.node.arm.assert_limits_ready()
                except ValueError:
                    pass
                else:
                    arm=self.ensure_arm_ready(_recovery=True)
            if align_only and arm.get('execution_ready'):
                try:
                    self.node.arm.assert_limits_ready()
                except ValueError:
                    pass
                else:
                    self._recovery_target=dict(t.get('joints') or {})
                    self.recovery={'active':False,'phase':'done','name':'恢复控制','message':'控制已就绪，无需重复内收或重启服务'}
                    return self.recovery_status()
            if not align_only and not return_only and not arm.get('execution_ready') and arm.get('control_mode') == 1 and t.get('moveit') and t.get('arm_jog_ready') and not arm.get('teach_active') and not arm.get('teach_pending') and not arm.get('reseed_required'):
                arm = self.ensure_arm_ready(_recovery=True)
            if client is not None and seq<=self._recovery_cancelled.get(client,-1):
                raise ValueError('本次恢复已取消，请重新点击')
            self._recovery_cancel.clear()
            self.node.arm.recovery_active = True
            self._recovery_target=target
            self._recovery_seen=time.monotonic()
            self.recovery = {'active': True, 'phase': 'recovering', 'pose_id':pose_id, 'name':pose_name,
                             'client':client,'seq':seq,'message': '正在恢复控制并回到'+pose_name, 'speed_deg_s':speed_deg_s,
                             'distance_mm':distance_mm if pose_id in ('relative_base_x','relative_base_x_back') else None}
            if align_only:
                self._recovery_target=None
                self.recovery.update(pose_id='control_ready',name='恢复控制',message='正在受控内收并恢复当前位置控制，不执行完整回位')
            if return_only:
                self.recovery.update(phase='waiting_stop', message='回位请求已接收，等待真实关节停稳',
                                     received_at=time.time(), timings_ms={})
                threading.Thread(target=self._return_after_stop, daemon=True,
                                 name='dog-ops-return').start()
            else:
                threading.Thread(target=self._recover_arm, args=(bool(arm.get('execution_ready')) and not align_only, align_only),
                                 daemon=True, name='dog-ops-recovery').start()
            return self.recovery_status()

    def recovery_heartbeat(self, client, seq):
        if self.recovery.get('active') and self.recovery.get('client')==client and self.recovery.get('seq')==seq:
            self._recovery_seen=time.monotonic()
        return {'ok':True}

    def _check_recovery_session(self):
        client=self.recovery.get('client');seq=self.recovery.get('seq')
        if client is not None and seq<=self._recovery_cancelled.get(client,-1):
            self._recovery_cancel.set()
            raise ValueError('本次回位已取消')
        from agx_arm_bridge.relative_shortcuts import SHORTCUTS
        if self.recovery.get('pose_id') in SHORTCUTS and time.monotonic()-self._recovery_seen>1.5:
            self._recovery_cancel.set()
            raise ValueError('相对运动操作端断联，已取消')
        # Accepted automatic returns are owned by the backend. Explicit stop,
        # feedback, chassis/estop checks and execution deadlines still apply.

    def cancel_recovery(self, data):
        client,seq=data.get('client'),data.get('seq')
        if client is not None:
            if not isinstance(client,str) or not 1<=len(client)<=100 or isinstance(seq,bool) or not isinstance(seq,int) or seq<0:
                raise ValueError('恢复取消会话无效')
            self._recovery_cancelled[client]=max(seq,self._recovery_cancelled.get(client,-1))
            if len(self._recovery_cancelled)>256:self._recovery_cancelled.pop(next(iter(self._recovery_cancelled)))
            if self.recovery.get('client')!=client or self.recovery.get('seq')!=seq:
                return {'stopping':False,'cancelled':True}
        self._recovery_cancel.set()
        self.arm_action('stop')
        return {'stopping':True}

    def _return_after_stop(self):
        """Normal return never starts service recovery or bypasses stop ACKs."""
        started = time.monotonic()
        deadline = started + 10.
        handed_off = False
        sync_requested = False
        safety_snapshot = None
        safety_watch = None
        try:
            while time.monotonic() < deadline:
                self._check_recovery_session()
                if self._recovery_cancel.is_set():
                    raise ValueError('回位已取消')
                checked_at = time.monotonic()
                chassis = (safety_watch.snapshot() if safety_watch is not None
                           else self.chassis_state(include_battery=False))
                safety_snapshot = (checked_at, chassis)
                estop = chassis.get('estop') or {}
                if (not chassis.get('connected') or not estop.get('available')
                        or estop.get('active') or (chassis.get('nav_serial') or {}).get('active')):
                    raise ValueError('底盘连接、导航或急停状态变化，回位未启动')
                arm = self.arm_status()
                t = arm.get('telemetry') or {}
                if not t.get('fresh') or t.get('error') or arm.get('fault_code'):
                    raise ValueError('反馈过期或设备故障，回位未启动')
                if t.get('holding'):
                    raise ValueError('仍在点动，请松开按钮后重新回位')
                if t.get('stop_pending') or arm.get('servo_driver_active'):
                    self.recovery.update(phase='waiting_stop', message='等待真实关节停稳及点动入口关闭')
                else:
                    self.recovery['timings_ms'].setdefault('stop_confirmed', round((time.monotonic()-started)*1000))
                    if t.get('busy') or t.get('controller_active'):
                        raise ValueError('其他动作仍在执行，回位未启动')
                    if arm.get('teach_active') or arm.get('teach_pending') or arm.get('reseed_required'):
                        raise ValueError('请先退出示教并完成控制器对齐')
                    self.recovery.update(phase='handoff', message='已停稳，正在确认轨迹控制就绪')
                    if not sync_requested and ((not t.get('arm_jog_ready') and arm.get('planning_reason'))
                            or (arm.get('last_jog_stop') or {}).get('timestamp',0)>getattr(self.node,'_last_return_sync_wall',0)):
                        # Direct Servo leaves the trajectory controller at its old pose.
                        # Close the gate and reseed planning only, using the existing path.
                        owner = (self.recovery.get('client'), self.recovery.get('seq'))
                        from agx_task_workflow.return_safety import ReturnSafetyWatch
                        safety_watch = ReturnSafetyWatch(
                            lambda: self.chassis_state(include_battery=False), safety_snapshot)
                        safety_watch.start()
                        def sync_guard():
                            self._check_recovery_session()
                            if (self._recovery_cancel.is_set() or not self.recovery['active']
                                    or owner != (self.recovery.get('client'), self.recovery.get('seq'))):
                                raise ValueError('回位对齐已取消')
                            # ROS callbacks only inspect a bounded-age sample. Its reader
                            # runs independently of arm snapshots and controller alignment.
                            state = safety_watch.snapshot()
                            estop = state.get('estop') or {}
                            if (not state.get('connected') or not estop.get('available')
                                    or estop.get('active') or (state.get('nav_serial') or {}).get('active')):
                                raise ValueError('安全状态变化，回位对齐已取消')
                        sync_guard()
                        self.node.request_planning_sync(return_guard=sync_guard)
                        sync_requested = True
                        deadline = time.monotonic() + 45.
                    if sync_requested and getattr(self.node.arm, 'planning_sync_pending', False):
                        elapsed = max(0, int(time.monotonic()-started))
                        self.recovery.update(
                            phase='aligning',
                            message=f'正在对齐控制器并核验碰撞，已等待 {elapsed} 秒；尚未开始回位，请勿重复点击')
                    if sync_requested and getattr(self.node.arm, 'planning_sync_error', None):
                        raise ValueError(self.node.arm.planning_sync_error)
                    if sync_requested and getattr(self.node.arm, 'planning_sync_pending', False):
                        if self._recovery_cancel.wait(.1):
                            raise ValueError('回位已取消')
                        continue
                    if not arm.get('execution_ready') and (
                            arm.get('control_mode') == 1 and arm.get('joint_ready')
                            and arm.get('enable_service') and t.get('moveit') and t.get('arm_jog_ready')):
                        arm = self.ensure_arm_ready(_recovery=True)
                    if arm.get('execution_ready'):
                        self._check_recovery_session()
                        if self._recovery_cancel.is_set():
                            raise ValueError('回位已取消')
                        self.recovery['timings_ms']['control_ready'] = round((time.monotonic()-started)*1000)
                        self.recovery.update(phase='planning', message='控制已就绪，正在提交回位规划')
                        if safety_watch is not None:
                            safety_watch.close()
                        handed_off = True
                        self._recover_arm_planned(resident=True)
                        return
                if self._recovery_cancel.wait(.1):
                    raise ValueError('回位已取消')
            raise ValueError('回位等待超时：'+self.recovery['message']+'；'+str(arm.get('planning_reason') or arm.get('jog_reason') or '执行未就绪')+'；未启动动作')
        except Exception as exc:
            _safety_logger.error('dog_ops_bridge.recovery_tick: recovery preparation failed (details omitted)')
            self.recovery.update(phase='failed', message=str(exc))
        finally:
            if safety_watch is not None:
                safety_watch.close()
            if not handed_off:
                self.node.arm.recovery_active = False
                self.recovery['active'] = False

    def _recover_arm(self, planned=False, align_only=False):
        if planned:
            self._recover_arm_planned()
            return
        prepared = False
        try:
            self._check_recovery_session()
            if self._recovery_cancel.is_set():
                raise ValueError('恢复已取消')
            self._retract_process = self.node.motion_units.start_prepare()
            deadline = time.monotonic()+150
            while self._retract_process.poll() is None:
                self._check_recovery_session()
                if self._recovery_cancel.wait(.4) or time.monotonic()>deadline:
                    raise ValueError('恢复已取消或超时')
                state = self.chassis_state(include_battery=False)
                if not state.get('connected') or (state.get('nav_serial') or {}).get('active') or not (state.get('estop') or {}).get('available') or (state.get('estop') or {}).get('active'):
                    raise ValueError('底盘连接、导航或急停状态变化，恢复停止')
            if self._retract_process.returncode:
                raise ValueError('准备单元失败，请查看对应 systemd journal')
            self.recovery['message'] = '内收准备完成，等待规划反馈恢复；不会继续移动' if align_only else '回位准备完成，正在恢复规划并核验完整开机姿态'
            deadline = time.monotonic()+(90 if align_only else 45)
            while time.monotonic()<deadline and not self._recovery_cancel.wait(.4):
                self._check_recovery_session()
                s = self.arm_status()
                t = s.get('telemetry') or {}
                if t.get('fresh') and t.get('moveit') and t.get('arm_jog_ready') and s.get('joint_ready') and not s.get('fault_code'):
                    self.ensure_arm_ready(_recovery=True)
                    prepared = True
                    break
            else:
                raise ValueError('回位后反馈或规划未就绪，请查看机械臂状态；导航仍受保护')
        except Exception as exc:
            _safety_logger.error('dog_ops_bridge._recover_arm: preparation unit failed (details omitted)')
            self.recovery.update(phase='failed', message=str(exc))
        finally:
            if self._retract_process and self._retract_process.poll() is None:
                self._retract_process.send_signal(signal.SIGINT)
                try:
                    self._retract_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._retract_process.terminate()
                    self._retract_process.wait(timeout=5)
            self.node.arm.recovery_active = False
            if not prepared:
                self.recovery['active'] = False
        if prepared and align_only:
            self._recovery_target = dict((self.arm_status().get('telemetry') or {}).get('joints') or {})
            self.recovery.update(active=False, phase='done', name='恢复控制', message='受控内收与规划对齐已核验；不会回初始位或继续旧任务')
            return
        if prepared:
            self.node.arm.recovery_active = True
            self._recover_arm_planned()

    def _recover_arm_planned(self, resident=False):
        """Return an enabled, unfolded arm through validated MoveIt planning."""
        log_path = _paths.record_log('dog_ops_recovery.log')
        try:
            if self._recovery_cancel.is_set():
                raise ValueError('恢复已取消')
            self._check_recovery_session()
            target = getattr(self, '_recovery_target', None)
            stow = self.recovery.get('pose_id') == 'stow'
            if stow:
                self._check_stow_gripper(self.arm_status().get('telemetry') or {})
            def at_target():
                s = self.arm_status()
                t = s.get('telemetry') or {}
                actual = t.get('joints') or {}
                return bool(target and t.get('fresh') and s.get('execution_ready') and not s.get('fault_code')
                            and all(name in actual and abs(actual[name]-q)<=math.radians(.15)
                                    for name,q in target.items()))
            if at_target():
                if stow:
                    return self._finish_stow(target)
                if self._recovery_cancel.wait(.8):
                    raise ValueError('恢复已取消')
                self._check_recovery_session()
                chassis = self.chassis_state(include_battery=False)
                estop = chassis.get('estop') or {}
                if not chassis.get('connected') or not estop.get('available') or estop.get('active') or (chassis.get('nav_serial') or {}).get('active'):
                    raise ValueError('底盘连接、导航或急停状态变化，恢复停止')
                if at_target():
                    self.recovery.update(phase='done', message='已核验机械臂稳定处于'+self.recovery.get('name','初始位置')+'；无需移动')
                    return
            self.recovery['message'] = '正在规划并执行回到'+self.recovery.get('name','初始位置')+'，等待真实关节到位'
            if resident:
                from agx_arm_bridge.relative_shortcuts import SHORTCUTS, ResidentShortcut
                action=self.recovery.get('pose_id','initial')
                if action in SHORTCUTS:
                    self._retract_process=ResidentShortcut(self.node.arm,action,self.recovery)
                else:
                    self._retract_process = ResidentReturn(self.node.arm, action, self.recovery.get('speed_deg_s',9.), self.recovery)
                self.recovery['timings_ms']['plan_submitted'] = round((time.time()-self.recovery['received_at'])*1000)
            else:
                self._launch_return(log_path,self.recovery.get('speed_deg_s',9.),self.recovery.get('pose_id','initial'))
            deadline = time.monotonic()+getattr(self,'_retract_timeout_s',200.)
            while self._retract_process.poll() is None:
                self._check_recovery_session()
                if self._recovery_cancel.wait(.1 if resident else .4) or time.monotonic()>deadline:
                    raise ValueError('恢复已取消或超时')
                s = self.chassis_state(include_battery=False)
                if not s.get('connected') or (s.get('nav_serial') or {}).get('active') or not (s.get('estop') or {}).get('available') or (s.get('estop') or {}).get('active'):
                    raise ValueError('底盘连接、导航或急停状态变化，恢复停止')
            if self._retract_process.returncode:
                raise ValueError(getattr(self._retract_process,'message','') or '归位单元失败，请查看对应 systemd journal')
            s = self.arm_status()
            t=s.get('telemetry') or {};actual=t.get('joints') or {}
            if stow:
                return self._finish_stow(target)
            if self._recovery_target is None:
                if not self._retract_process.verified(s):
                    raise ValueError('相对动作结束，但真实位置未通过到位核验')
            elif (not t.get('fresh') or not s.get('execution_ready') or s.get('fault_code')
                    or any(k not in actual or abs(actual[k]-v)>math.radians(.15) for k,v in self._recovery_target.items())):
                raise ValueError('回位程序结束，但所选目标的真实关节或执行状态未通过核验')
            self.recovery.update(phase='done', message='已核验到达'+self.recovery.get('name','初始位置')+'；不会自动继续其他任务')
        except Exception as exc:
            _safety_logger.error('dog_ops_bridge.DogOpsBridge._recover_arm_planned: exception handled (details omitted)')
            self.recovery.update(phase='failed', message=str(exc))
        finally:
            if self._retract_process and self._retract_process.poll() is None:
                self._retract_process.send_signal(signal.SIGINT)
                try:
                    self._retract_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._retract_process.terminate()
                    self._retract_process.wait(timeout=5)
            self.node.arm.recovery_active = False
            self.recovery['active'] = False

    def _launch_return(self, log_path, speed_deg_s=9., pose_id='initial'):
        from agx_studio_common.speed_limits import requested_speed
        speed_deg_s=requested_speed(speed_deg_s)
        from agx_arm_bridge.saved_pose import select_pose
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        select_pose({'pose_id':pose_id},JOINT_LIMITS)
        # A joint cannot travel more than its configured angular range.
        self._retract_timeout_s=max(200.,max(math.degrees(hi-lo) for lo,hi in JOINT_LIMITS.values())/speed_deg_s+60.)
        if self._recovery_cancel.is_set():
            raise ValueError('回位已取消')
        self._retract_process = self.node.motion_units.start_return(pose_id, speed_deg_s)
        if self._recovery_cancel.is_set():
            self._retract_process.send_signal(signal.SIGINT)
            raise ValueError('回位提交期间已取消')

    def login(self, username, password):
        return self.node.chassis.login(username, password)

    def announce_boot_home(self):
        """Use chassis TTS; voice failure must never block motion readiness."""
        try:
            from agx_task_workflow.boot_voice import play
            return play(self.node.chassis._client())
        except Exception as exc:
            _exception_logger.warning('dog_ops_bridge.DogOpsBridge.announce_boot_home: exception handled (details omitted)')
            return {'interface_accepted':False,'message':'回位成功，但底盘语音播报失败：'+str(exc)}

    def cleanup_boot_voice(self):
        from agx_task_workflow.boot_voice import cleanup_due, cleanup
        try:
            if not cleanup_due(): return
            if self.node.chassis.client is None:
                from agx_task_workflow.boot_home import CONFIG
                from agx_studio_common.credentials import read_chassis_credentials
                config=read_chassis_credentials(CONFIG)
                self.login(config['username'],config['password'])
            cleanup(self.node.chassis._client())
        except Exception:
            _exception_logger.warning('dog_ops_bridge.DogOpsBridge.cleanup_boot_voice: exception handled (details omitted)')
            pass  # Keep the cleanup marker and retry without affecting motion.

    def _battery(self):
        if time.monotonic() - self._battery_at < 2:
            return self._battery_value
        with self._battery_lock:
            if time.monotonic() - self._battery_at < 2:
                return self._battery_value
            try:
                import websocket
                socket = websocket.create_connection('ws://'+self.node.chassis.HOST+':'+str(self.node.chassis.port)+'/api/rt', timeout=2)
                try:
                    socket.send(json.dumps({'op': 'subscribe', 'topic': '/bms_soc'}))
                    deadline = time.monotonic() + 3
                    socket.settimeout(1)
                    while time.monotonic() < deadline:
                        try:
                            item = json.loads(socket.recv())
                        except websocket.WebSocketTimeoutException:
                            continue
                        if item.get('topic') == '/bms_soc':
                            value = (item.get('msg') or {}).get('data')
                            if isinstance(value, (int, float)) and math.isfinite(value):
                                self._battery_value = float(value)
                                self._battery_at = time.monotonic()
                                return self._battery_value
                finally:
                    socket.close()
            except Exception:
                _exception_logger.warning('dog_ops_bridge.DogOpsBridge._battery: exception handled (details omitted)')
                pass
            self._battery_value = None
            self._battery_at = time.monotonic()
            return None

    def chassis_state(self, include_battery=True):
        response = (self.node.chassis.state() if include_battery
                    else self.node.chassis.state(include_pose=False))
        if not response.get('connected'):
            return {'connected': False, 'estop': {}, 'battery_percent': None}
        state = response.get('state') or {}
        return {
            'connected': True,
            'running': state.get('running'),
            'map_id': state.get('map_id'),
            'nav_serial': state.get('nav_serial') or {},
            'estop': state.get('estop') or {},
            'pose': response.get('pose'),
            'localization': response.get('localization'),
            'battery_percent': self._battery() if include_battery else self._battery_value,
        }

    def chassis_arrived(self, waypoint_id):
        result = business(self.node.chassis._client().status_arrived(waypoint_id))
        return result if isinstance(result,dict) else {}

    def chassis_maps(self):
        return self.node.chassis.maps()['maps']

    def chassis_tasks(self):
        data = business(self.node.chassis._client().tasks())
        return data.get('tasks', []) if isinstance(data, dict) else data

    def chassis_current_run(self):
        return business(self.node.chassis._client().tasks_current_run()) or {}

    def chassis_map(self, map_id):
        client = self.node.chassis._client()
        info = business(client.maps_get(map_id)) or {}
        points = business(client.waypoints(map_id))
        if isinstance(points, dict):
            points = points.get('waypoints', [])
        if not isinstance(info, dict) or not isinstance(points, list):
            raise ValueError('地图或工作点数据格式错误')
        return {**info, 'waypoints': points}

    def chassis_command(self, command, **data):
        if command not in ('stop','stop_nav','relocalize'):
            require_boot_home()
        if self.recovery['active'] and command not in ('stop', 'stop_nav'):
            raise ValueError('机械臂正在恢复，暂时禁止底盘动作')
        if command == 'goto' and not self.arm_status().get('travel_ready'):
            raise ValueError('机械臂未在已核验的开机行走姿态，请先恢复回位')
        if command in ('stand', 'sit'):
            request = {'cmd': 'posture', 'posture': command}
        elif command in ('start', 'goto', 'relocalize'):
            request = {'cmd': command, **data}
        elif command in ('stop', 'stop_nav'):
            request = {'cmd': command}
        else:
            raise ValueError('不支持的底盘操作')
        self.node.workflow.navigation_guard(request)
        result = self.node.chassis.command(request)
        accepted = business(result['result']) if 'result' in result else {}
        return accepted if isinstance(accepted, dict) else {'result': accepted}

    def camera_action(self, action):
        name = {'start_camera': 'camera', 'start_detector': 'valve_detector'}.get(action)
        if name is None:
            raise ValueError('不支持的相机操作')
        ok, message = self.node._start(name)
        if not ok:
            raise ValueError(message)
        return {'ok': True, 'message': message}

    def camera_status(self):
        return self.node._status()

    def arm_status(self):
        status = self.node.arm.snapshot()
        telemetry = status.get('telemetry') or {}
        retract = self._retract_process
        return {
            **status,
            'fault_code': telemetry.get('error') or 0,
            'busy': telemetry.get('busy'),
            'travel_ready': bool(telemetry.get('fresh') and self.node.arm.at_initial_position()),
            'retract': {'returncode': retract.poll(), 'pid': getattr(retract, 'pid', None), 'unit': getattr(retract, 'unit', None), 'timeout_s':getattr(self,'_retract_timeout_s',200.)} if retract else None,
        }

    def _heartbeat(self, seq):
        begun = time.monotonic()
        while not self._heartbeat_stop.wait(.25):
            try:
                pose = (self.node.arm.snapshot().get('saved_pose') or {})
                if pose.get('client') == 'dog_ops' and pose.get('seq') == seq:
                    if pose.get('phase') in ('done', 'failed', 'stopped') and not pose.get('active'):
                        break
                    self.node.arm.submit({'cmd': 'saved_pose_heartbeat', 'client': 'dog_ops', 'seq': seq})
                elif time.monotonic() - begun > 10:
                    break
            except Exception:
                _safety_logger.error('dog_ops_bridge.DogOpsBridge._heartbeat: exception handled (details omitted)')
                break

    def arm_action(self, action, **data):
        if self.recovery['active'] and action != 'stop':
            raise ValueError('机械臂正在恢复')
        if action == 'saved_pose_move':
            from agx_arm_bridge.saved_pose import select_pose
            from agx_arm_bridge.arm_bridge import JOINT_LIMITS
            pose_id=data.get('pose_id','recognition')
            select_pose({'pose_id':pose_id},JOINT_LIMITS)
            self._arm_seq += 1
            seq = self._arm_seq
            self.node.arm.submit({'cmd': 'saved_pose_move', 'client': 'dog_ops', 'seq': seq, 'pose_id':pose_id, 'speed_deg_s':positive_speed(data.get('speed_deg_s',9.), '关节速度 °/s')})
            self._heartbeat_stop.clear()
            self._heartbeat_thread = threading.Thread(target=self._heartbeat, args=(seq,), daemon=True)
            self._heartbeat_thread.start()
            return {'queued': True, 'seq': seq}
        if action == 'return_initial_pose':
            if self._retract_process and self._retract_process.poll() is None:
                raise ValueError('机械臂回收正在执行')
            self._recovery_cancel.clear()
            log_path = _paths.record_log('dog_ops_retract.log')
            self._launch_return(log_path,data.get('speed_deg_s',9.))
            return {'started': True, 'pid': self._retract_process.pid, 'unit': getattr(self._retract_process, 'unit', None)}
        if action == 'stop':
            self.point_valve.stop()
            self._recovery_cancel.set()
            self._heartbeat_stop.set()
            if self._retract_process and self._retract_process.poll() is None:
                self._retract_process.send_signal(signal.SIGINT)
            self.node.arm.submit({'cmd': 'stop', 'client': 'dog_ops'})
            return {'queued': True}
        raise ValueError('不支持的机械臂操作')


class ResidentReturn:
    """Process-shaped adapter over the existing, checked saved-pose state machine."""
    pid = None
    unit = None
    def __init__(self, arm, pose, speed, recovery=None):
        self.arm = arm
        self.recovery = recovery
        self.origin = ((arm.snapshot().get('telemetry') or {}).get('joints') or {}) if recovery else {}
        self.seq = time.monotonic_ns()
        self.returncode = None
        self.deadline = time.monotonic()+5.
        arm.submit({'cmd':'saved_pose_move','client':'dog_ops_recovery','seq':self.seq,
                    'pose_id':pose,'speed_deg_s':speed})

    def poll(self):
        if self.returncode is not None:return self.returncode
        snapshot = self.arm.snapshot()
        state = snapshot.get('saved_pose') or {}
        if self.recovery:
            t = snapshot.get('telemetry') or {};actual=t.get('joints') or {}
            if t.get('fresh') and self.origin and all(n in actual for n in self.origin) and max(abs(actual[n]-q) for n,q in self.origin.items())>.001:
                self.recovery['timings_ms'].setdefault('first_motion_observed', round((time.time()-self.recovery['received_at'])*1000))
        if state.get('seq') != self.seq:
            if time.monotonic()>self.deadline:self.send_signal(signal.SIGINT)
            return self.returncode
        phase = state.get('phase')
        if phase in ('failed','stopped'):self.returncode=1
        elif phase=='done':self.returncode=0
        return self.returncode

    def send_signal(self, sig):
        self.arm.submit({'cmd':'stop','client':'dog_ops_recovery','seq':self.seq})
        self.returncode=1

    def terminate(self):self.send_signal(signal.SIGTERM)
    def wait(self, timeout):return self.returncode
