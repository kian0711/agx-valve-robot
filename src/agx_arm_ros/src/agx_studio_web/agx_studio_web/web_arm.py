"""Web adapter for the existing supervised Nero jogging bridge."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.web_arm')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import math
from collections import deque
import json
import queue
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from ament_index_python.packages import get_package_share_directory
from std_srvs.srv import SetBool
from std_msgs.msg import Bool
from sensor_msgs.msg import JointState
from moveit_msgs.srv import GetMotionPlan
from moveit_msgs.msg import Constraints, JointConstraint, DisplayTrajectory
from agx_arm_bridge import arm_bridge
from agx_arm_bridge.urdf_mesh import dae_buffer
from agx_arm_bridge.continuous_jog import ContinuousJog, speed_values
from agx_arm_bridge.motion_speed import positive_speed, target_duration
from agx_arm_bridge.xyz_move import xyz_absolute_target
from agx_arm_bridge.saved_pose import SavedPoseControl
from agx_arm_bridge.limit_recovery import LimitRecovery, LIMIT_CHECK_COMMANDS
from agx_task_workflow.boot_home import boot_status, require_boot_home


from agx_studio_web.snapshot_diagnostics import snapshot_boundary


class WebArm(LimitRecovery, SavedPoseControl, ContinuousJog, arm_bridge.Bridge):
    def __init__(self):
        self.telemetry = {}
        self.workflow_owner = None
        self.workflow_stop_reason = None
        self.workflow_events = deque(maxlen=128)
        self.workflow_event_cursor = 0
        self.xyz_active=False
        self.xyz_operation={'phase':'idle'}
        self.xyz_seq=None
        self.xyz_client=None
        self.xyz_heartbeat_at=0.
        self.event = {}
        self.last_jog_stop = {}
        self.inbox = queue.Queue(maxsize=100)
        self._input_lock = threading.Lock()
        self._cancelled_sequences = {}
        self.owner = None
        self.enabled_result = None
        self.enable_result_serial = 0
        self.teach_result_serial = 0
        self.teach_result_ok = None
        arm_bridge.emit = self.receive
        super().__init__()
        self.init_continuous()
        self.init_saved_pose()
        self.init_limit_recovery()
        self.enable_client = self.create_client(SetBool, '/enable_agx_arm')
        self.teach_client = self.create_client(SetBool, '/drag_teach')
        self.joint_plan_client = self.create_client(GetMotionPlan, '/plan_kinematic_path')
        self.teach_active = False
        self.teach_pending = False
        self.reseed_required = False
        self.reseed_after = 0.
        self.teach_recovering = False
        self.leader_angles = {}
        self.leader_at = 0.
        self.create_subscription(Bool, '/feedback/drag_teach_active', self._teach_state, 10)
        self.create_subscription(JointState, '/feedback/leader_joint_states', self._leader, 10)
        self.model = []
        self.visuals = []
        self.mesh_buffers = {}
        self.link_transforms = {}
        self.model_source = ''
        self.initial_joints = {}
        try:
            from agx_arm_bridge.initial_pose import load_initial_target
            self.initial_joints = load_initial_target(limits=arm_bridge.JOINT_LIMITS)
        except (OSError, ValueError, KeyError):
            _exception_logger.warning('web_arm.WebArm.__init__: exception handled (details omitted)')
            pass
        self.model_error = ''
        try:
            root = Path(get_package_share_directory('agx_arm_description'))
            import xacro
            source = root / ('agx_arm_urdf/nero/urdf/nero_description.urdf'
                             if self.effector_type == 'none' else
                             'agx_arm_urdf/nero/urdf/nero_with_gripper_description.xacro')
            self.model_source = str(source.resolve())
            tree = ET.fromstring(xacro.process_file(str(source)).toxml())
            for link in tree.findall('link'):
                for visual in link.findall('visual'):
                    mesh = visual.find('geometry/mesh')
                    if mesh is None:
                        continue
                    uri = mesh.attrib['filename']
                    package, relative = uri.removeprefix('package://').split('/', 1)
                    mesh_path = Path(get_package_share_directory(package)) / relative
                    ident = str(len(self.visuals))
                    self.mesh_buffers[ident] = dae_buffer(mesh_path)
                    origin = visual.find('origin')
                    self.visuals.append({'id': ident, 'link': link.attrib['name'], 'uri': uri,
                        'xyz': [float(v) for v in origin.attrib.get('xyz', '0 0 0').split()] if origin is not None else [0, 0, 0],
                        'rpy': [float(v) for v in origin.attrib.get('rpy', '0 0 0').split()] if origin is not None else [0, 0, 0],
                        'scale': [float(v) for v in mesh.attrib.get('scale', '1 1 1').split()],
                        'vertices': len(self.mesh_buffers[ident])//36})
                    spec = self.visuals[-1]
                    local = np.eye(4)
                    r, p, y = spec['rpy']
                    local[:3, :3] = self._rotation([0, 0, 1], y) @ self._rotation([0, 1, 0], p) @ self._rotation([1, 0, 0], r) @ np.diag(spec['scale'])
                    local[:3, 3] = spec['xyz']
                    spec['matrix'] = local.tolist()
            for joint in tree.findall('joint'):
                origin = joint.find('origin')
                axis = joint.find('axis')
                mimic = joint.find('mimic')
                self.model.append({
                    'name': joint.attrib['name'], 'type': joint.attrib['type'],
                    'parent': joint.find('parent').attrib['link'],
                    'child': joint.find('child').attrib['link'],
                    'xyz': [float(v) for v in origin.attrib.get('xyz', '0 0 0').split()] if origin is not None else [0, 0, 0],
                    'rpy': [float(v) for v in origin.attrib.get('rpy', '0 0 0').split()] if origin is not None else [0, 0, 0],
                    'axis': [float(v) for v in axis.attrib['xyz'].split()] if axis is not None else [1, 0, 0],
                    'mimic': dict(mimic.attrib) if mimic is not None else None,
                })
        except Exception as exc:
            _exception_logger.warning('web_arm.WebArm.__init__: exception handled (details omitted)')
            self.model_error = str(exc)

    def receive(self, message):
        if hasattr(self,'saved_pose_active'):self.saved_pose_receive(message)
        if self.xyz_active and (message.get('type')=='stopped' or (message.get('type')=='error' and message.get('seq')==self.xyz_seq)):
            self.xyz_active=False
            self.xyz_operation.update(phase='stopped',message=message.get('message','已请求停止'))
        if self.xyz_active and message.get('type')=='execute' and isinstance(message.get('ok'),bool):
            self.xyz_active=False
            self.xyz_operation.update(phase='done' if message['ok'] else 'failed',message=message.get('message','轨迹执行完成' if message['ok'] else '执行失败'))
        if self.xyz_active and message.get('type')=='plan' and message.get('ok') is False and message.get('seq')==self.xyz_seq:
            self.xyz_active=False
            self.xyz_operation.update(phase='failed',message=message.get('message','规划失败'))
        if getattr(self, 'stop_verifying', False):
            if message.get('type') == 'stopped' or (message.get('type') == 'jog' and message.get('state') == 'stopped'):
                message = dict(message, state='stopping', message='已请求停止，等待真实关节反馈确认停稳')
                if message['type'] == 'stopped':
                    message['type'] = 'stopping'
            elif message.get('type') == 'telemetry':
                message = dict(message, stop_pending=True, arm_jog_ready=False,
                               arm_jog_reason='停止确认中，禁止启动新运动')
        if message.get('type') == 'telemetry':
            self.telemetry = message
        else:
            self.event = dict(message, timestamp=time.time())
            if message.get('type') == 'jog' and message.get('state') == 'stopped':
                self.last_jog_stop = self.event
            self.workflow_event_cursor += 1
            self.workflow_events.append((self.workflow_event_cursor, self.event))

    def workflow_sample(self):
        sample = dict(self.telemetry, effector_type=self.effector_type,
                      gripper_installed=self.effector_type == "agx_gripper")
        sample.update(fresh=time.monotonic()-self.tcp_at < .8 and time.monotonic()-self.joints_at < .8 and time.monotonic()-self.status_at < .8,
                      busy=self.busy, holding=self.hold_active, xyz_active=self.xyz_active, controller_active=self.arm_action_active or self.gripper_action_active)
        effort = dict(zip(self.joints.name, self.joints.effort)) if self.joints else {}
        effort = {k:float(effort[k]) for k in arm_bridge.JOINT_LIMITS if k in effort}
        sample['effort_nm'] = effort
        sample['effort_valid'] = sample['fresh'] and len(effort)==7 and all(math.isfinite(v) for v in effort.values()) and any(abs(v)>.00001 for v in effort.values())
        sample['execution_ready'] = (not getattr(self, 'stop_verifying', False) and sample['fresh'] and self.status is not None
            and getattr(self.status,'ctrl_mode',None)==1 and self.enabled_result is True
            and not self.teach_active and not self.teach_pending and not self.reseed_required
            and self._arm_jog_alignment()[0] and self.execute_action.server_is_ready())
        return sample

    def submit(self, data):
        if data.get('cmd') in ('jog_stop', 'stop', 'disable'):
            from agx_studio_common.stop_trace import trace_stop
            release = data.get('release_wall_ms')
            # Client clock is untrusted and cannot establish server-side latency.
            trace_stop(self, 'web_received', seq=data.get('seq'),
                       browser_release_wall_ms=release if type(release) in (int, float) and 0 <= release < 1e16 else None,
                       browser_clock='untrusted_client')
        from agx_studio_common.speed_limits import validate_web_command
        validate_web_command(data)
        if data.get('cmd') in ('jog_start','jog_heartbeat') and 'joystick_space' in data:
            from agx_arm_bridge.joystick_vector import vector_command
            vector_command(data)
            for key,limit in (('speed_mm_s',12.5),('speed_deg_s',7.5)):
                value=data.get(key)
                if type(value) not in (int,float) or not 0 < value <= limit:
                    raise ValueError('机械臂摇杆速度超出范围')
        if self.effector_type == "none" and data.get("cmd") in ("workflow_gripper", "workflow_gripper_preview"):
            raise ValueError("未安装末端执行器")
        if getattr(self, 'stop_verifying', False) and data.get('cmd') not in ('stop', 'disable', 'jog_stop', 'jog_heartbeat', 'xyz_heartbeat', 'saved_pose_heartbeat'):
            raise ValueError('停止尚未确认，请等待停稳；超时请使用实体急停')
        if data.get('cmd') not in ('stop','disable','saved_pose_heartbeat','xyz_heartbeat','jog_heartbeat','jog_stop') and data.get('client') != 'dog_ops_recovery':
            require_boot_home()
        if getattr(self, 'recovery_active', False):
            if data.get('cmd') in ('stop', 'disable'):
                self.recovery_stop()
            elif data.get('client') != 'dog_ops_recovery':
                raise ValueError('机械臂恢复中，请等待完成或先停止')
        allowed = {'enable', 'disable', 'jog_start', 'jog_heartbeat', 'jog_stop', 'stop', 'preview', 'teach_on', 'teach_off', 'joint_start', 'joint_preview'}
        allowed |= {'workflow_plan','workflow_execute','workflow_gripper','workflow_gripper_preview'}
        allowed |= {'xyz_move','xyz_preview','xyz_heartbeat'}
        allowed |= {'saved_pose_move','saved_pose_heartbeat'}
        if data.get('cmd') not in allowed:
            raise ValueError('无效机械臂操作')
        if data['cmd']=='stop' and data.get('seq') is not None:
            self.cancel_sequence(str(data.get('client','')),int(data['seq']))
        if data['cmd']=='saved_pose_heartbeat':
            if self.saved_pose_active and data.get('client')==self.saved_pose_client and data.get('seq')==self.saved_pose_seq:
                self.saved_pose_heartbeat_at=time.monotonic()
            return
        if self.saved_pose_active and data['cmd'] in ('stop','disable'):
            self.cancel_sequence(self.saved_pose_client,self.saved_pose_seq)
        if self.saved_pose_active and data['cmd'] not in ('stop','disable'):
            raise ValueError('记录位置操作进行中，请等待完成或先停止')
        if data['cmd']=='xyz_heartbeat':
            if data.get('client')==self.xyz_client and data.get('seq')==self.xyz_seq:
                self.xyz_heartbeat_at=time.monotonic()
            return
        if data['cmd'] in ('stop','disable') and self.xyz_active:
            self.cancel_sequence(self.xyz_client,self.xyz_seq)
        if data['cmd'] in ('xyz_move','xyz_preview') and (self.xyz_active or self.busy or self.hold_active):
            raise ValueError('已有运动或规划正在进行，请等待完成或先停止')
        if self.workflow_owner and data['cmd'] not in ('stop','disable') and data.get('client') != self.workflow_owner:
            raise ValueError('阀门作业正在占用机械臂，请先停止作业')
        if data['cmd'] in ('jog_start','joint_start') and data.get('release_protocol') != 3:
            raise ValueError('按键控制已升级，请刷新网页后再操作')
        if data['cmd'] == 'jog_stop' and data.get('seq') is not None:
            self.cancel_sequence(str(data.get('client','')), int(data['seq']))
        if data['cmd'] in LIMIT_CHECK_COMMANDS:
            self.assert_limits_ready()
        self.inbox.put_nowait(data)

    def cancel_sequence(self, client, seq):
        if not client or len(client) > 100 or seq < 0:
            raise ValueError('无效按键会话')
        with self._input_lock:
            self._cancelled_sequences[client] = max(seq, self._cancelled_sequences.get(client,-1))
            if len(self._cancelled_sequences) > 256:
                self._cancelled_sequences.pop(next(iter(self._cancelled_sequences)))

    def sequence_cancelled(self, client, seq):
        with self._input_lock:
            return seq <= self._cancelled_sequences.get(client,-1)

    def _check_execution_start(self, seq):
        self.assert_recovery_deadline()
        if self.owner and self.sequence_cancelled(self.owner,int(seq)):
            raise ValueError('按键已松开，禁止执行本次轨迹')
        return super()._check_execution_start(seq)

    def process(self):
        self.tick_limit_recovery()
        self.tick_saved_pose()
        if self.xyz_active and time.monotonic()-self.xyz_heartbeat_at>1.5:
            self.cancel_sequence(self.xyz_client,self.xyz_seq)
            self._stop('XYZ 执行页面心跳中断，已请求停止')
        if self.workflow_stop_reason is not None:
            reason=self.workflow_stop_reason
            self.workflow_stop_reason=None
            self._stop(reason)
            self.owner=None
        while not self.inbox.empty():
            data = self.inbox.get_nowait()
            cmd = data['cmd']
            try:
                token = str(data.get('client', ''))
                if getattr(self, 'stop_verifying', False) and cmd not in ('stop', 'disable', 'jog_stop', 'jog_heartbeat'):
                    raise ValueError('停止尚未确认，已拒绝排队运动')
                if self.workflow_owner and cmd not in ('stop','disable') and token != self.workflow_owner:
                    raise ValueError('阀门作业占用机械臂，已拒绝其他页面的排队操作')
                if self.saved_pose_active and cmd not in ('stop','disable'):
                    raise ValueError('记录位置操作占用机械臂')
                if cmd in LIMIT_CHECK_COMMANDS:
                    self.assert_limits_ready()
                if cmd=='saved_pose_move':
                    self.start_saved_pose(data)
                    continue
                if cmd in ('xyz_move','xyz_preview'):
                    self.start_xyz(data,execute=cmd=='xyz_move')
                    continue
                if cmd.startswith('workflow_'):
                    if not self.workflow_owner or token != self.workflow_owner:
                        raise ValueError('阀门作业已停止或会话失效')
                    if self.teach_active or self.teach_pending:
                        raise ValueError('请退出示教并等待控制器对齐')
                    if cmd in ('workflow_execute','workflow_gripper') and not self.workflow_sample()['execution_ready']:
                        raise ValueError('请先通过网页使能机械臂，并确认跟随模式及规划控制器已就绪')
                    if cmd == 'workflow_plan':
                        self._healthy()
                        aligned, reason = self._arm_jog_alignment()
                        if not aligned: raise ValueError(reason)
                        self.joint_verify_target = None
                        self.owner = token
                        pose=self.tcp.pose
                        self.preview_desired_duration=target_duration(
                            [pose.position.x,pose.position.y,pose.position.z],
                            [pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w],
                            data['target'],data.get('speed_mm_s',5.),data.get('speed_deg_s',3.))
                        self.plan_target(data)
                    elif cmd == 'workflow_execute': self.execute_plan(data)
                    else: self.gripper_command(data, dry_run=cmd=='workflow_gripper_preview')
                    continue
                if cmd in ('jog_start','joint_start') and self.sequence_cancelled(token,int(data['seq'])):
                    self.receive({'type':'jog','state':'cancelled','seq':data['seq'],'message':'已松开，本次移动已取消'})
                    continue
                if cmd in ('teach_on', 'teach_off'):
                    if self.hold_active or self.busy or self.arm_action_active or self.gripper_action_active or self.teach_pending:
                        raise ValueError('请停止运动后切换示教模式')
                    if not self.teach_client.service_is_ready():
                        raise ValueError('拖动示教服务未就绪')
                    self.teach_pending = True
                    enabled = cmd == 'teach_on'
                    future = self.teach_client.call_async(SetBool.Request(data=enabled))
                    future.add_done_callback(lambda f, value=enabled: self._teach_result(f, value))
                    continue
                if cmd in ('jog_start', 'preview', 'joint_start', 'joint_preview'):
                    if self.teach_active or self.teach_pending:
                        raise ValueError('请先退出拖动示教，再进行页面微调')
                    if self.owner and self.owner != token and (self.hold_active or self.busy):
                        raise ValueError('另一页面正在控制机械臂')
                    if not token or len(token) > 100:
                        raise ValueError('缺少控制会话')
                    if self.hold_active or self.busy:
                        raise ValueError('机械臂正在规划或运动')
                    self.owner = token
                    if cmd == 'joint_start':
                        self.start_continuous(data)
                        continue
                    if cmd == 'joint_preview':
                        self.start_joint(data, preview=True)
                        continue
                    if cmd == 'jog_start':
                        self.start_continuous(data)
                        continue
                    mm, deg = arm_bridge.validate_jog_steps(data.get('step_mm', 2.), data.get('step_deg', .5))
                    speed_values(data)
                    data.update(step_mm=mm, step_deg=deg)
                    if cmd == 'preview':
                        self.preview_hold(data)
                    else:
                        self.start_hold(data)
                elif cmd == 'jog_heartbeat':
                    if token == self.owner and not self.sequence_cancelled(token,int(data.get('seq',-1))):
                        self.hold_heartbeat(data)
                elif cmd == 'jog_stop':
                    seq = data.get('seq')
                    if token == self.owner and (seq is None or int(seq) == self.hold_seq):
                        self.cancel_sequence(token,self.hold_seq)
                        if self.hold_active or self.busy in ('planning','executing','verifying'):
                            self._stop('按键松开，已请求停止')
                        self.owner = None
                elif cmd == 'stop':
                    if self.owner and self.hold_seq is not None:
                        self.cancel_sequence(self.owner,self.hold_seq)
                    self._stop('网页已请求停止')
                    self.owner = None
                else:
                    if self.hold_active or self.busy or self.arm_action_active:
                        raise ValueError('请先停止运动再切换使能状态')
                    if not self.enable_client.service_is_ready():
                        raise ValueError('底层驱动未就绪，请先启动机械臂驱动')
                    value = cmd == 'enable'
                    self.enabled_result = None
                    future = self.enable_client.call_async(SetBool.Request(data=value))
                    future.add_done_callback(lambda f, v=value: self._enabled(f, v))
            except Exception as exc:
                _safety_logger.error('web_arm.WebArm.process: exception handled (details omitted)')
                if cmd in ('xyz_move','xyz_preview'):
                    if not self.xyz_active or data.get('seq')==self.xyz_seq:
                        self.xyz_active=False
                        self.xyz_operation={'phase':'failed','seq':data.get('seq'),'message':str(exc)}
                self.receive({'type': 'error', 'seq': data.get('seq'), 'message': str(exc)})
        self.pump()

    def start_xyz(self,data,execute):
        if self.teach_active or self.teach_pending or self.reseed_required:
            raise ValueError('请先退出示教并等待控制器对齐')
        self._healthy()
        if self.busy or self.hold_active or self.arm_action_active or self.gripper_action_active or self.gripper_busy:
            raise ValueError('机械臂或夹爪正在运动')
        if not data.get('client') or self.sequence_cancelled(str(data['client']),int(data['seq'])):
            raise ValueError('执行会话无效或已取消')
        aligned,reason=self._arm_jog_alignment()
        if not aligned:raise ValueError(reason)
        if execute and not self.workflow_sample()['execution_ready']:
            raise ValueError('请先点击“一键启动 · 准备执行”，确认机械臂已使能')
        pose=self.tcp.pose
        if data.get('coordinate_mode')!='absolute':
            raise ValueError('XYZ 已改为末端绝对位置，请刷新页面后重试')
        target,duration,tolerance=xyz_absolute_target([pose.position.x,pose.position.y,pose.position.z],
            [pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w],data['target_mm'],data['speed_mm_s'])
        self.owner=self.xyz_client=str(data['client']);self.xyz_seq=int(data['seq'])
        self.xyz_active=True;self.xyz_execute=execute;self.xyz_heartbeat_at=time.monotonic()
        self.xyz_position_tolerance=tolerance;self.joint_verify_target=None
        self.preview_desired_duration=duration
        self.xyz_operation={'phase':'planning','seq':self.xyz_seq,'target':target,'speed_mm_s':float(data['speed_mm_s']),
                            'message':'正在规划 XYZ 合成直线路径'}
        self.plan_target({'seq':self.xyz_seq,'target':target})

    def _plan_result(self,future,seq,target,generation):
        super()._plan_result(future,seq,target,generation)
        if self.busy == 'planning':return  # A bounded continuity refinement is pending.
        if not self.xyz_active or seq!=self.xyz_seq:return
        if self.plan is None or self.plan_seq!=seq:
            self.xyz_active=False;self.xyz_operation.update(phase='failed',message=self.event.get('message','XYZ 规划失败'));return
        if not self.xyz_execute:
            self.xyz_active=False;self.xyz_operation.update(phase='preview',message='规划通过；未执行运动')
            return
        if time.monotonic()-self.xyz_heartbeat_at>1.5:
            self._stop('规划完成时页面已断联，禁止执行');return
        self.xyz_operation.update(phase='executing',message='正在执行；等待真实 TCP 到位')
        self.execute_plan({'seq':seq})

    def start_joint(self, data, preview=False):
        if self.teach_active or self.teach_pending or self.reseed_required:
            raise ValueError('请退出示教并等待控制器对齐')
        actual = self._healthy()
        aligned, reason = self._arm_jog_alignment()
        if not preview and not aligned:
            raise ValueError(reason)
        if self.arm_action_active or self.gripper_action_active or self.busy or self.hold_active:
            raise ValueError('请等待当前运动结束')
        if not self.joint_plan_client.service_is_ready():
            raise ValueError('关节规划服务未就绪')
        name, direction, step = str(data.get('joint')), int(data.get('direction',0)), float(data.get('joint_step_deg',1.))
        arm_bridge.joint_target(actual,name,direction,step)
        self.hold_joint_name = name
        self.hold_axis = 6
        self.hold_direction = direction
        self.hold_step_deg = step
        self.hold_step_mm = 2.
        self.hold_speed_deg_s = positive_speed(data.get('speed_deg_s',3.), '关节速度 °/s')
        self.hold_seq = int(data['seq'])
        self.hold_started_at = self.hold_heartbeat_at = time.monotonic()
        self.hold_joint_origin = actual[name]
        self.hold_active = not preview
        self.plan_joint_segment(preview=preview)

    def plan_joint_segment(self, preview=False):
        try:
            actual = self._healthy()
            joint = self.hold_joint_name
            remaining = 10.-abs(math.degrees(actual[joint]-self.hold_joint_origin))
            if remaining < .2:
                self._stop('已达到单次关节点动 10° 上限')
                return
            target = arm_bridge.joint_target(actual,joint,self.hold_direction,min(self.hold_step_deg,remaining))
            self.operation_generation += 1
            generation, seq = self.operation_generation, self.hold_seq
            self.busy = 'planning'
            self.plan = self.plan_seq = None
            self.hold_plan_ready = False
            self.joint_verify_target = target
            pose = self.tcp.pose
            self.verify_target = {'p':[pose.position.x,pose.position.y,pose.position.z],
                                 'q':[pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w]}
            request = GetMotionPlan.Request()
            req = request.motion_plan_request
            req.group_name = 'arm'
            req.start_state.joint_state = self.joints
            req.start_state.is_diff = True
            req.allowed_planning_time = 2.
            req.num_planning_attempts = 1
            req.max_velocity_scaling_factor = 1.0
            req.max_acceleration_scaling_factor = 1.0
            goal = Constraints()
            goal.joint_constraints = [JointConstraint(joint_name=k,position=v,tolerance_above=.0001,tolerance_below=.0001,weight=1.) for k,v in target.items()]
            req.goal_constraints = [goal]
            future = self.joint_plan_client.call_async(request)
            future.add_done_callback(lambda f: self._joint_planned(f,generation,seq,joint,actual,target,preview))
            self.receive({'type':'progress','message':f'正在规划 {joint} 单关节路径'})
        except Exception as exc:
            _safety_logger.error('web_arm.WebArm.plan_joint_segment: exception handled (details omitted)')
            self.busy = None
            if self.hold_active:
                self._stop(str(exc))
            else:
                self.receive({'type':'plan','ok':False,'message':str(exc)})

    def _joint_planned(self, future, generation, seq, joint, actual, target, preview):
        if generation != self.operation_generation or self.busy != 'planning':
            return
        self.busy = None
        try:
            result = future.result().motion_plan_response
            if result.error_code.val != 1 or not result.trajectory.joint_trajectory.points:
                raise ValueError(f'关节路径规划失败，错误码 {result.error_code.val}')
            trajectory = result.trajectory.joint_trajectory
            if set(trajectory.joint_names) != set(arm_bridge.JOINT_LIMITS):
                raise ValueError('规划轨迹关节不完整')
            for point in trajectory.points:
                for k,v in zip(trajectory.joint_names,point.positions):
                    lo,hi = arm_bridge.JOINT_LIMITS[k]
                    if not math.isfinite(v) or not lo <= v <= hi:
                        raise ValueError('轨迹超出关节限位')
                    if k != joint and abs(v-actual[k]) > .0005:
                        raise ValueError('路径需要其他关节联动，已拒绝单关节操作')
                    if abs(v-actual[k]) > math.radians(self.hold_step_deg+.2):
                        raise ValueError('轨迹关节偏转超出所选步长')
            self.plan = result.trajectory
            self.plan_start = dict(zip(trajectory.joint_names,trajectory.points[0].positions))
            self.plan_seq, self.plan_at = seq, time.monotonic()
            duration = self._retime_plan(abs(target[joint]-actual[joint])/math.radians(self.hold_speed_deg_s))
            display = DisplayTrajectory()
            display.trajectory_start.joint_state = self.joints
            display.trajectory = [self.plan]
            self.visual_plan.publish(display)
            self.receive({'type':'plan','ok':True,'seq':seq,'joint':joint,'target_deg':round(math.degrees(target[joint]),3),
                          'duration_s':round(duration,3),'message':f'{joint} 关节路径已通过规划检查'})
            if self.hold_active and not preview:
                self.hold_plan_ready = True
                self.hold_plan_ready_at = time.monotonic()
        except Exception as exc:
            _safety_logger.error('web_arm.WebArm._joint_planned: exception handled (details omitted)')
            self.plan = None
            if self.hold_active:
                self._stop(str(exc))
            else:
                self.receive({'type':'plan','ok':False,'seq':seq,'message':str(exc)})

    def _teach_state(self, msg):
        if self.teach_active and not msg.data:
            self.reseed_required = True
            self.reseed_after = time.monotonic()
        self.teach_active = msg.data

    def _leader(self, msg):
        self.leader_angles = dict(zip(msg.name, msg.position))
        self.leader_at = time.monotonic()

    def _teach_result(self, future, enabled):
        self.teach_pending = False
        self.teach_result_serial = getattr(self, 'teach_result_serial', 0) + 1
        self.teach_result_ok = False
        try:
            result = future.result()
            self.teach_result_ok = result.success
            if result.success:
                self.teach_active = enabled
                self.plan = self.plan_seq = None
                if not enabled:
                    self.reseed_required = True
                    self.reseed_after = time.monotonic()
                    self.teach_recovering = True
            self.receive({'type': 'teach', 'ok': result.success,
                          'requested_cmd': 'teach_on' if enabled else 'teach_off', 'message': result.message})
        except Exception as exc:
            _safety_logger.error('web_arm.WebArm._teach_result: exception handled (details omitted)')
            self.receive({'type': 'error', 'message': str(exc)})

    def ready_for_reseed(self):
        if self.teach_active or self.teach_pending:
            return False
        try:
            self._healthy()
            if self.reseed_required and min(self.joints_at, self.tcp_at, self.status_at) <= self.reseed_after:
                return False
            # Direct Servo jogging moves the real arm without updating MoveIt's
            # fake controller state. Reseed from fresh feedback at any pose.
            return True
        except ValueError:
            return False

    def _enabled(self, future, value):
        self.enable_result_serial = getattr(self, 'enable_result_serial', 0) + 1
        try:
            result = future.result()
            if result.success:
                self.enabled_result = value
                if value and self.limit_recovery['phase']=='failed':
                    self._limit_attempted=False
                    self.limit_recovery={'phase':'idle','message':''}
            self.receive({'type': 'enable', 'ok': result.success, 'message': result.message})
        except Exception as exc:
            _safety_logger.error('web_arm.WebArm._enabled: exception handled (details omitted)')
            self.receive({'type': 'error', 'message': str(exc)})

    @staticmethod
    def _rotation(axis, angle):
        axis = np.asarray(axis, dtype=float)
        axis /= np.linalg.norm(axis)
        x, y, z = axis
        skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
        return np.eye(3) + math.sin(angle)*skew + (1-math.cos(angle))*(skew@skew)

    def geometry(self):
        angles = self.telemetry.get('joints', {})
        if self.teach_active and time.monotonic()-self.leader_at < .8:
            angles = dict(self.leader_angles, gripper=self.telemetry.get('joints', {}).get('gripper', 0.))
        if not self.model:
            return []
        angles = dict(angles)
        for joint in self.model:
            mimic = joint.get('mimic')
            if mimic and mimic['joint'] in angles:
                angles[joint['name']] = angles[mimic['joint']]*float(mimic.get('multiplier', 1))+float(mimic.get('offset', 0))
        children = {j['child'] for j in self.model}
        parents = {j['parent'] for j in self.model}
        matrices = {p: np.eye(4) for p in parents-children}
        remaining = list(self.model)
        segments = []
        for _ in range(len(self.model)):
            for joint in remaining[:]:
                if joint['parent'] not in matrices:
                    continue
                if joint['type'] != 'fixed' and joint['name'] not in angles:
                    remaining.remove(joint)
                    continue
                transform = np.eye(4)
                roll, pitch, yaw = joint['rpy']
                rotation = self._rotation([0, 0, 1], yaw) @ self._rotation([0, 1, 0], pitch) @ self._rotation([1, 0, 0], roll)
                transform[:3, :3] = rotation
                transform[:3, 3] = joint['xyz']
                motion = np.eye(4)
                if joint['type'] in ('revolute', 'continuous'):
                    motion[:3, :3] = self._rotation(joint['axis'], angles[joint['name']])
                elif joint['type'] == 'prismatic':
                    motion[:3, 3] = np.asarray(joint['axis'])*angles[joint['name']]
                parent = matrices[joint['parent']]
                child = parent @ transform @ motion
                matrices[joint['child']] = child
                segments.append({'a': parent[:3, 3].tolist(), 'b': child[:3, 3].tolist(), 'name': joint['name']})
                remaining.remove(joint)
        self.link_transforms = {name: matrix.tolist() for name, matrix in matrices.items()}
        return segments

    @snapshot_boundary
    def snapshot(self):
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
            from agx_studio_web.snapshot_diagnostics import log_snapshot_exception
            log_snapshot_exception(self, exc, _safety_logger)
            reason = str(exc)
        if self.teach_recovering and not reason:
            self.teach_recovering = False
        elif self.teach_recovering and not self.teach_active:
            reason = '恢复微调中：' + reason
        segments = self.geometry()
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
        return {'telemetry': display, 'event': self.event,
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

    def at_initial_position(self):
        if not self.initial_joints:
            return False
        try:
            angles = self._healthy()
            return all(abs(angles[k]-q) < math.radians(.5) for k, q in self.initial_joints.items())
        except (ValueError, KeyError):
            return False
