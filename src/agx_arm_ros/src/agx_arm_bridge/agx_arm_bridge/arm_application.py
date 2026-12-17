"""Mechanical arm application; independent of Web, task hosting and presentation."""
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
from pathlib import Path

from std_srvs.srv import SetBool
from std_msgs.msg import Bool
from sensor_msgs.msg import JointState
from moveit_msgs.srv import GetMotionPlan
from moveit_msgs.msg import Constraints, JointConstraint, DisplayTrajectory
from agx_arm_bridge import arm_bridge
from agx_arm_bridge.continuous_jog import ContinuousJog, speed_values
from agx_arm_bridge.motion_speed import positive_speed, target_duration
from agx_arm_bridge.xyz_move import xyz_absolute_target
from agx_arm_bridge.saved_pose import SavedPoseControl
from agx_arm_bridge.limit_recovery import LimitRecovery, LIMIT_CHECK_COMMANDS
from agx_studio_common.boot_gate import boot_status, require_boot_home


from agx_arm_bridge.arm_commands import submit_command, process_commands
from agx_arm_bridge.arm_state import snapshot as snapshot_state
from agx_arm_bridge.arm_model import ArmModel


class ArmApplication(LimitRecovery, SavedPoseControl, ContinuousJog, arm_bridge.Bridge):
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
        super().__init__(event_sink=self.receive)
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
        self.initial_joints = {}
        try:
            from agx_arm_bridge.initial_pose import load_initial_target
            self.initial_joints = load_initial_target(limits=arm_bridge.JOINT_LIMITS)
        except (OSError, ValueError, KeyError):
            _exception_logger.warning('web_arm.WebArm.__init__: exception handled (details omitted)')
            pass
        self.model_view = ArmModel(self.effector_type)
        for name in ('model', 'visuals', 'mesh_buffers', 'link_transforms', 'model_source', 'model_error'):
            setattr(self, name, getattr(self.model_view, name))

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
        return submit_command(self, data)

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
        return process_commands(self)

    def start_xyz(self,data,execute):
        from agx_arm_bridge.wrist_rotation import RETIRED_ROTATIONS, RETIRED_MESSAGE
        if data.get('shortcut') in RETIRED_ROTATIONS:
            raise ValueError(RETIRED_MESSAGE)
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
        position=[pose.position.x,pose.position.y,pose.position.z]
        quaternion=[pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w]
        shortcut=data.get('shortcut') if data.get('coordinate_mode')=='shortcut' else None
        waypoints=[]
        spin_speed = 4.
        if shortcut is not None:
            if data.get('client')!='dog_ops_recovery' or not self.recovery_active:
                raise ValueError('相对快捷运动必须经统一恢复会话提交')
            from agx_arm_bridge.relative_shortcuts import shortcut_target
            if shortcut == arm_bridge.gripper_local_z.ACTION:
                spin_speed = positive_speed(data.get('speed_deg_s', 4.), '夹爪自转关节速度 °/s')
            target, duration, waypoints = shortcut_target(
                position, quaternion, shortcut, data.get('distance_mm'),
                model_xml=getattr(self, '_planning_urdf', None), speed_deg_s=spin_speed)
            tolerance=min(.002,max(.00005,float(data['distance_mm'])/4000.)) if shortcut in ('relative_base_x','relative_base_x_back') else .002
        else:
            if data.get('coordinate_mode')!='absolute':
                raise ValueError('XYZ 已改为末端绝对位置，请刷新页面后重试')
            target,duration,tolerance=xyz_absolute_target(position,quaternion,data['target_mm'],data['speed_mm_s'])
        self.owner=self.xyz_client=str(data['client']);self.xyz_seq=int(data['seq'])
        self.xyz_active=True;self.xyz_execute=execute;self.xyz_heartbeat_at=time.monotonic()
        self.xyz_position_tolerance=tolerance;self.joint_verify_target=None
        self.preview_desired_duration=duration
        self.xyz_operation={'phase':'planning','seq':self.xyz_seq,'target':target,'speed_mm_s':float(data['speed_mm_s']),
                            'message':'正在规划完整相对路径' if shortcut else '正在规划 XYZ 合成直线路径',
                            'shortcut':shortcut,'client':self.xyz_client,'position_tolerance':tolerance}
        if shortcut == arm_bridge.gripper_local_z.ACTION:
            self.xyz_operation['speed_deg_s'] = spin_speed
        command={'seq':self.xyz_seq,'target':target}
        if waypoints:command['waypoints']=[self._target_pose(p).pose for p in waypoints]
        self.plan_target(command)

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

    _rotation = staticmethod(ArmModel._rotation)

    def geometry(self):
        angles = self.telemetry.get('joints', {})
        if self.teach_active and time.monotonic() - self.leader_at < .8:
            angles = dict(self.leader_angles, gripper=self.telemetry.get('joints', {}).get('gripper', 0.))
        segments = self.model_view.geometry(angles)
        self.link_transforms = self.model_view.link_transforms
        return segments

    def snapshot(self, *, jog_only=False):
        return snapshot_state(self, jog_only=jog_only)

    def at_initial_position(self):
        if not self.initial_joints:
            return False
        try:
            angles = self._healthy()
            return all(abs(angles[k]-q) < math.radians(.5) for k, q in self.initial_joints.items())
        except (ValueError, KeyError):
            return False


# Existing imports and external API names remain supported.
WebArm = ArmApplication
