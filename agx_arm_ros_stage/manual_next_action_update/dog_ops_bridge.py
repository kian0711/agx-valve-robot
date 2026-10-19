"""Adapter from the mobile workflow to the running AGX Web node.

All chassis motion uses the existing ChassisWeb/hrsnav path. No other robot SDK
is used here. This module does not start motion during import or construction.
"""

import json
import math
from .motion_speed import positive_speed
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from .point_valve_task import PointValveTask
from .chassis_web import business
from .boot_home import boot_status, require_boot_home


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
            if self.recovery['active'] and not _recovery:
                raise ValueError('机械臂正在恢复')
            state = self.chassis_state()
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
        return {**result, 'target_reached':reached, 'boot_home':gate, 'travel_ready': status.get('travel_ready'),
                'execution_ready': status.get('execution_ready'), 'alarms': reasons}

    def recover_arm(self, speed_deg_s=9., pose_id='initial', client=None, seq=None):
        speed_deg_s=positive_speed(speed_deg_s, '关节速度 °/s')
        from .saved_pose import select_pose
        from .arm_bridge import JOINT_LIMITS
        pose_id,pose_name,target=select_pose({'pose_id':pose_id},JOINT_LIMITS)
        if client is not None and (not isinstance(client,str) or not 1<=len(client)<=100 or isinstance(seq,bool) or not isinstance(seq,int) or seq<0):
            raise ValueError('恢复会话无效')
        with self._recovery_lock:
            if client is not None and seq<=self._recovery_cancelled.get(client,-1):
                raise ValueError('本次恢复已取消，请重新点击')
            if self.recovery['active']:
                raise ValueError('机械臂恢复正在执行')
            state = self.chassis_state()
            if not state.get('connected') or not (state.get('estop') or {}).get('available') or (state.get('estop') or {}).get('active'):
                raise ValueError('请先连接底盘并确认急停可用且未触发')
            if (state.get('nav_serial') or {}).get('active'):
                raise ValueError('请先停止底盘导航')
            arm = self.arm_status()
            t = arm.get('telemetry') or {}
            if not t.get('fresh') or t.get('error') or t.get('busy') or t.get('holding') or t.get('controller_active') or (self._retract_process and self._retract_process.poll() is None):
                raise ValueError('机械臂反馈异常或动作仍在运行，不能恢复')
            # Re-enable only when that is the sole missing condition. A real
            # start-limit/planning error needs recovery, not an enable timeout.
            if (not arm.get('execution_ready') and arm.get('joint_ready') and not arm.get('jog_reason')
                    and arm.get('control_mode') == 1 and t.get('moveit') and t.get('arm_jog_ready')
                    and not arm.get('teach_active') and not arm.get('teach_pending') and not arm.get('reseed_required')):
                arm = self.ensure_arm_ready(_recovery=True)
            if client is not None and seq<=self._recovery_cancelled.get(client,-1):
                raise ValueError('本次恢复已取消，请重新点击')
            self._recovery_cancel.clear()
            self.node.arm.recovery_active = True
            self._recovery_target=target
            self._recovery_seen=time.monotonic()
            self.recovery = {'active': True, 'phase': 'recovering', 'pose_id':pose_id, 'name':pose_name,
                             'client':client,'seq':seq,'message': '正在恢复控制并回到'+pose_name, 'speed_deg_s':speed_deg_s}
            threading.Thread(target=self._recover_arm, args=(bool(arm.get('execution_ready')),),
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
        if self.recovery.get('client') and time.monotonic()-self._recovery_seen>1.5:
            self._recovery_cancel.set()
            raise ValueError('回位页面心跳中断，恢复已停止')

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

    def _recover_arm(self, planned=False):
        if planned:
            self._recover_arm_planned()
            return
        units = ['agx-arm-servo.service', 'agx-arm-planning.service', 'agx-arm-driver.service']
        log_path = Path('/home/dog/agx_arm_ws/records/dog_ops_recovery.log')
        prepared = False
        try:
            self._check_recovery_session()
            subprocess.run(['systemctl', '--user', 'stop', *units], check=True, timeout=45, capture_output=True)
            if self._recovery_cancel.is_set():
                raise ValueError('恢复已取消')
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open('w') as log:
                from .arm_bridge import JOINT_LIMITS
                self._retract_process = subprocess.Popen(
                    ['/usr/bin/python3', '/home/dog/nero_autostart/startup.py',
                     '--prepare-planning', '--limits-json', json.dumps(JOINT_LIMITS)],
                    stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic()+150
            while self._retract_process.poll() is None:
                self._check_recovery_session()
                if self._recovery_cancel.wait(.4) or time.monotonic()>deadline:
                    raise ValueError('恢复已取消或超时')
                state = self.chassis_state()
                if not state.get('connected') or (state.get('nav_serial') or {}).get('active') or not (state.get('estop') or {}).get('available') or (state.get('estop') or {}).get('active'):
                    raise ValueError('底盘连接、导航或急停状态变化，恢复停止')
            if self._retract_process.returncode:
                raise ValueError(log_path.read_text(errors='replace')[-1600:])
            self.recovery['message'] = '回位准备完成，正在恢复规划并核验完整开机姿态'
        except Exception as exc:
            self.recovery.update(phase='failed', message=str(exc))
        finally:
            if self._retract_process and self._retract_process.poll() is None:
                self._retract_process.send_signal(signal.SIGINT)
                try:
                    self._retract_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._retract_process.terminate()
                    self._retract_process.wait(timeout=5)
            try:
                subprocess.run(['systemctl', '--user', 'start', *units], check=True, timeout=45, capture_output=True)
                if self.recovery['phase'] != 'failed':
                    deadline = time.monotonic()+45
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
                self.recovery.update(phase='failed', message=str(exc))
            self.node.arm.recovery_active = False
            if not prepared:
                self.recovery['active'] = False
        if prepared:
            self.node.arm.recovery_active = True
            self._recover_arm_planned()

    def _recover_arm_planned(self):
        """Return an enabled, unfolded arm through validated MoveIt planning."""
        log_path = Path('/home/dog/agx_arm_ws/records/dog_ops_recovery.log')
        try:
            if self._recovery_cancel.is_set():
                raise ValueError('恢复已取消')
            self._check_recovery_session()
            self.recovery['message'] = '正在规划并执行回到'+self.recovery.get('name','初始位置')+'，等待真实关节到位'
            self._launch_return(log_path,self.recovery.get('speed_deg_s',9.),self.recovery.get('pose_id','initial'))
            deadline = time.monotonic()+getattr(self,'_retract_timeout_s',200.)
            while self._retract_process.poll() is None:
                self._check_recovery_session()
                if self._recovery_cancel.wait(.4) or time.monotonic()>deadline:
                    raise ValueError('恢复已取消或超时')
                s = self.chassis_state()
                if not s.get('connected') or (s.get('nav_serial') or {}).get('active') or not (s.get('estop') or {}).get('available') or (s.get('estop') or {}).get('active'):
                    raise ValueError('底盘连接、导航或急停状态变化，恢复停止')
            if self._retract_process.returncode:
                raise ValueError(log_path.read_text(errors='replace')[-1600:])
            s = self.arm_status()
            t=s.get('telemetry') or {};actual=t.get('joints') or {}
            if (not t.get('fresh') or not s.get('execution_ready') or s.get('fault_code')
                    or any(k not in actual or abs(actual[k]-v)>math.radians(.15) for k,v in self._recovery_target.items())):
                raise ValueError('回位程序结束，但所选目标的真实关节或执行状态未通过核验')
            self.recovery.update(phase='done', message='已核验到达'+self.recovery.get('name','初始位置')+'；不会自动继续其他任务')
        except Exception as exc:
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
        speed_deg_s=positive_speed(speed_deg_s, '关节速度 °/s')
        from .saved_pose import select_pose
        from .arm_bridge import JOINT_LIMITS
        select_pose({'pose_id':pose_id},JOINT_LIMITS)
        import shlex
        # A joint cannot travel more than its configured angular range.
        from .arm_bridge import JOINT_LIMITS
        self._retract_timeout_s=max(200.,max(math.degrees(hi-lo) for lo,hi in JOINT_LIMITS.values())/speed_deg_s+60.)
        script = Path('/home/dog/agx_arm_ws/src/hrsnav/return_initial_pose.py')
        if not script.is_file():
            raise ValueError('机械臂回收脚本不存在')
        log_path.parent.mkdir(parents=True, exist_ok=True)
        command = (
            'set -e; source /opt/ros/humble/setup.bash; '
            'source /home/dog/agx_arm_ws/install/setup.bash; '
            f'exec /usr/bin/python3 /home/dog/agx_arm_ws/src/hrsnav/return_initial_pose.py --execute --speed-deg-s {speed_deg_s!r} --pose-id {shlex.quote(pose_id)}'
        )
        with log_path.open('ab') as log:
            self._retract_process = subprocess.Popen(
                ['/bin/bash', '-lc', command], stdout=log, stderr=subprocess.STDOUT,
                env={**os.environ, 'ROS_DOMAIN_ID': os.environ.get('ROS_DOMAIN_ID', '0'),
                     'RMW_IMPLEMENTATION': os.environ.get('RMW_IMPLEMENTATION', 'rmw_fastrtps_cpp')})

    def login(self, username, password):
        return self.node.chassis.login(username, password)

    def announce_boot_home(self):
        """Use chassis TTS; voice failure must never block motion readiness."""
        try:
            from .boot_voice import play
            return play(self.node.chassis._client())
        except Exception as exc:
            return {'interface_accepted':False,'message':'回位成功，但底盘语音播报失败：'+str(exc)}

    def cleanup_boot_voice(self):
        from .boot_voice import cleanup_due,cleanup
        try:
            if not cleanup_due(): return
            if self.node.chassis.client is None:
                from .boot_home import CONFIG
                config=json.loads(CONFIG.read_text())
                self.login(config['username'],config['password'])
            cleanup(self.node.chassis._client())
        except Exception:
            pass  # Keep the cleanup marker and retry without affecting motion.

    def _battery(self):
        if time.monotonic() - self._battery_at < 2:
            return self._battery_value
        with self._battery_lock:
            if time.monotonic() - self._battery_at < 2:
                return self._battery_value
            try:
                import websocket
                socket = websocket.create_connection('ws://192.168.123.100:8888/api/rt', timeout=2)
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
                pass
            self._battery_value = None
            self._battery_at = time.monotonic()
            return None

    def chassis_state(self, include_battery=True):
        response = self.node.chassis.state()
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
        if command == 'stand':
            request = {'cmd': 'posture', 'posture': 'stand'}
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
            'retract': {'returncode': retract.poll(), 'pid': retract.pid, 'timeout_s':getattr(self,'_retract_timeout_s',200.)} if retract else None,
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
                break

    def arm_action(self, action, **data):
        if self.recovery['active'] and action != 'stop':
            raise ValueError('机械臂正在恢复')
        if action == 'saved_pose_move':
            if data.get('pose_name') != '阀门识别位置':
                raise ValueError('未核对的机械臂保存姿态')
            self._arm_seq += 1
            seq = self._arm_seq
            self.node.arm.submit({'cmd': 'saved_pose_move', 'client': 'dog_ops', 'seq': seq, 'speed_deg_s':positive_speed(data.get('speed_deg_s',9.), '关节速度 °/s')})
            self._heartbeat_stop.clear()
            self._heartbeat_thread = threading.Thread(target=self._heartbeat, args=(seq,), daemon=True)
            self._heartbeat_thread.start()
            return {'queued': True, 'seq': seq}
        if action == 'return_initial_pose':
            if self._retract_process and self._retract_process.poll() is None:
                raise ValueError('机械臂回收正在执行')
            log_path = Path('/home/dog/agx_arm_ws/records/dog_ops_retract.log')
            self._launch_return(log_path,data.get('speed_deg_s',9.))
            return {'started': True, 'pid': self._retract_process.pid}
        if action == 'stop':
            self.point_valve.stop()
            self._recovery_cancel.set()
            self._heartbeat_stop.set()
            if self._retract_process and self._retract_process.poll() is None:
                self._retract_process.send_signal(signal.SIGINT)
            self.node.arm.submit({'cmd': 'stop', 'client': 'dog_ops'})
            return {'queued': True}
        raise ValueError('不支持的机械臂操作')
