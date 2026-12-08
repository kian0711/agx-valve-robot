"""Arm planning lifecycle; no HTTP, camera, chassis or task imports."""
import logging
import queue
import time

_exception_logger = logging.getLogger('valve_detector.planning_lifecycle')


class PlanningLifecycle:
    def __init__(self, arm, *, launch, managed, publisher_factory):
        self.arm = arm
        self._launch = launch
        self._managed = managed
        self._publisher_factory = publisher_factory
        self._arm_commands = queue.Queue(maxsize=30)
        self._sync_since = None
        self._sync_pending = False
        self._last_sync = 0.

    @property
    def commands(self):
        return self._arm_commands

    def process_arm_launches(self):
        self._tick_fast_sync()
        while not self._arm_commands.empty():
            command = self._arm_commands.get_nowait()
            cmd = command['cmd']
            if cmd == 'sync_planning':
                guard = command.get('return_guard')
                try:
                    if guard is not None: guard()
                    elif getattr(self.arm, 'recovery_active', False):
                        raise ValueError('回位占用控制器')
                except ValueError as exc:
                    self._sync_pending = False
                    self.arm.planning_sync_pending = False
                    self.arm.planning_sync_error = str(exc)
                    self.arm.receive({'message': str(exc)})
                    continue
                self._sync_pending = False
                if (self.arm.hold_active or self.arm.busy or self.arm.arm_action_active
                        or self.arm.gripper_action_active or self.arm.servo_driver_active
                        or getattr(self.arm, 'stop_verifying', False) or not self.arm.ready_for_reseed()):
                    self.arm.planning_sync_pending = False
                    self.arm.planning_sync_error = '机械臂状态变化，对齐未启动'
                    continue
                if guard is not None and self.arm.effector_type in ('none', 'agx_gripper'):
                    self._begin_fast_sync(guard)
                    continue
                self._last_sync = time.monotonic()
                self.arm.control_joints = None
                self.arm.control_joints_at = 0.
                result = self._launch('restart', 'moveit')
                if result.returncode == 0:
                    self.arm.reseed_required = False
                self.arm.planning_sync_pending = False
                self.arm.plan = self.arm.plan_seq = None
                self.arm.receive({'message': '正在按当前位置对齐微调控制器' if result.returncode == 0 else result.stderr.strip()})
                continue
            result = self._launch('start', cmd)
            self.arm.receive({'message': '服务启动命令已发送' if result.returncode == 0 else result.stderr.strip()})


    def _begin_fast_sync(self, guard):
        # Called only after control_enable(False) has acknowledged closure.
        from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        import math
        try:
            guard()
            actual = self.arm._healthy()
            names = list(JOINT_LIMITS)
            if any(n not in actual or not math.isfinite(actual[n]) or not JOINT_LIMITS[n][0] <= actual[n] <= JOINT_LIMITS[n][1] for n in names):
                raise ValueError('对齐反馈关节无效')
            if not hasattr(self, '_sync_pub'):
                self._sync_pub = self._publisher_factory(JointTrajectory, '/arm_controller/joint_trajectory', 1)
            # The mock arm and gripper controllers have separate topics. Both
            # must match measured feedback before the output gate can reopen.
            targets = [(self._sync_pub, names)]
            if self.arm.effector_type == 'agx_gripper':
                self.arm._gripper_ready(allow_disabled=True)
                grip = actual.get('gripper')
                if grip is None or not math.isfinite(grip) or not 0. <= grip <= .1:
                    raise ValueError('夹爪反馈无效，未启动对齐')
                names = [*names, 'gripper']
                if not hasattr(self, '_sync_gripper_pub'):
                    self._sync_gripper_pub = self._publisher_factory(
                        JointTrajectory, '/gripper_controller/joint_trajectory', 1)
                targets.append((self._sync_gripper_pub, ['gripper']))
            self._sync_pending = True
            self.arm.receive({'message': '正在快速对齐控制器状态；尚未开始回位'})
            self._fast_sync = {'guard':guard,'target':{n:actual[n] for n in names},
                               'started':time.monotonic(),'sent':None,'stable':None,
                               'publishers':targets,'probe':None}
        except Exception as exc:
            self._finish_fast_sync(str(exc))


    def _finish_fast_sync(self, error=None):
        state = getattr(self, '_fast_sync', None)
        probe = state.get('probe') if state else None
        if probe is not None and not probe.done():
            probe.cancel()
        self.arm.planning_sync_error = error
        if error is None:self._last_return_sync_wall=time.time()
        self._fast_sync = None
        self._sync_pending = False
        self.arm.planning_sync_pending = False
        self.arm.plan = self.arm.plan_seq = None
        self.arm.receive({'message':error or '轨迹状态已快速对齐到真实关节'})


    def _tick_fast_sync(self):
        state = getattr(self, '_fast_sync', None)
        if state is None:return
        try:
            import math
            from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
            state['guard']()
            if (self.arm.hold_active or self.arm.busy or self.arm.arm_action_active
                    or self.arm.gripper_action_active or self.arm.servo_driver_active
                    or getattr(self.arm,'stop_verifying',False)):
                raise ValueError('动作状态变化，对齐已取消')
            actual = self.arm._healthy()
            if 'gripper' in state['target']:
                self.arm._gripper_ready(allow_disabled=True)
            now = time.monotonic()
            if any(n not in actual or not math.isfinite(actual[n])
                   or abs(actual[n]-v) > (.0002 if n == 'gripper' else .002)
                   for n,v in state['target'].items()):
                raise ValueError('真机关节变化，对齐已取消')
            if now-state['started']>4.:
                raise ValueError('快速对齐超时，未启动回位')
            if state['sent'] is None:
                if any(pub.get_subscription_count()<1 for pub, _ in state['publishers']):
                    return
                for pub, names in state['publishers']:
                    msg=JointTrajectory();msg.joint_names=names
                    point=JointTrajectoryPoint()
                    point.positions=[state['target'][n] for n in names]
                    point.velocities=[0.]*len(names)
                    point.time_from_start.sec=0;point.time_from_start.nanosec=100000000
                    msg.points=[point]
                    pub.publish(msg)
                state['sent']=now
                return
            control=self.arm.control_joints
            q=dict(zip(control.name,control.position)) if control else {}
            aligned=(self.arm.control_joints_at>state['sent'] and now-self.arm.control_joints_at<.2
                     and all(n in q and math.isfinite(q[n])
                             and abs(q[n]-v)<(.0002 if n == 'gripper' else .002)
                             for n,v in state['target'].items()))
            if not aligned:
                state['stable']=None
                if state['probe'] is not None:
                    state['probe'].cancel()
                    state['probe']=None
                return
            if state['stable'] is None:state['stable']=now
            if now-state['stable']>=.1 and self._fast_sync_valid(state):
                self._finish_fast_sync()
        except Exception as exc:
            self._finish_fast_sync(str(exc))


    def _fast_sync_valid(self, state):
        # Discovery alone cannot establish a healthy planner. Require its live
        # collision check while output remains closed, including the gripper.
        from moveit_msgs.srv import GetStateValidity
        from moveit_msgs.msg import RobotState
        from sensor_msgs.msg import JointState
        if (not self.arm.joint_plan_client.service_is_ready()
                or not self.arm.execute_action.server_is_ready()):
            return False
        if not hasattr(self, '_fast_validity_client'):
            self._fast_validity_client = self.arm.create_client(
                GetStateValidity, '/check_state_validity')
        probe = state['probe']
        if probe is not None:
            if not probe.done():
                return False
            response = probe.result()
            if response is None or not response.valid:
                raise ValueError('当前姿态未通过 MoveIt 碰撞核验，未启动回位')
            return True
        if self._fast_validity_client.service_is_ready():
            request = GetStateValidity.Request()
            request.group_name = 'arm'
            joints = JointState()
            joints.name = list(state['target'])
            joints.position = list(state['target'].values())
            request.robot_state = RobotState(joint_state=joints, is_diff=True)
            state['probe'] = self._fast_validity_client.call_async(request)
        return False


    def sync_after_home(self):
        if getattr(self.arm, 'recovery_active', False):
            return
        # Direct Servo movement intentionally leaves MoveIt's trajectory state
        # behind. Only a mode change needs automatic reseeding; planned moves
        # request it explicitly from the Prepare action.
        if not self._managed() or self._sync_pending or not self.arm.reseed_required:
            return
        ready = (self.arm.ready_for_reseed() and self.arm.cartesian_service.service_is_ready()
                 and not self.arm.busy and not self.arm.hold_active and not self.arm.arm_action_active
                 and not self.arm.gripper_action_active)
        if not ready:
            self._sync_since = None
            return
        now = time.monotonic()
        if self._sync_since is None:
            self._sync_since = now
        if now-self._sync_since < 2:
            return
        try:
            self.request_planning_sync()
        except ValueError as exc:
            self._sync_since = None
            _exception_logger.warning('planning sync rejected or failed')
            self.arm.receive({'message': str(exc)})


    def request_planning_sync(self, *, return_guard=None):
        if not self._managed() or self._sync_pending:
            raise ValueError('规划控制器对齐已在进行或服务不可用')
        if return_guard is not None:
            return_guard()
        if ((getattr(self.arm, 'recovery_active', False) and return_guard is None) or getattr(self.arm, 'stop_verifying', False)
                or self.arm.hold_active or self.arm.busy or self.arm.arm_action_active
                or self.arm.gripper_action_active or self.arm.servo_driver_active
                or not self.arm.ready_for_reseed()):
            raise ValueError('机械臂尚未停稳，不能对齐规划控制器')
        if not self.arm.cartesian_service.service_is_ready() or not self.arm.gate_service.service_is_ready():
            raise ValueError('规划服务或控制门未就绪')
        from std_srvs.srv import SetBool
        self._sync_pending = True
        self.arm.planning_sync_pending = True
        self.arm.planning_sync_error = None
        future = self.arm.gate_service.call_async(SetBool.Request(data=False))
        def closed(done):
            try:
                if return_guard is not None: return_guard()
                if not done.result().success:
                    raise ValueError('关闭控制门失败')
                if (self.arm.hold_active or self.arm.busy or self.arm.servo_driver_active
                        or getattr(self.arm, 'stop_verifying', False)):
                    raise ValueError('机械臂正在运动，对齐已取消')
                self._arm_commands.put_nowait({'cmd': 'sync_planning', 'return_guard': return_guard})
            except Exception as exc:
                self._sync_pending = False
                self.arm.planning_sync_pending = False
                self.arm.planning_sync_error = str(exc)
                self._last_sync = time.monotonic()
                _exception_logger.warning('planning sync rejected or failed')
                self.arm.receive({'message': str(exc)})
        future.add_done_callback(closed)
