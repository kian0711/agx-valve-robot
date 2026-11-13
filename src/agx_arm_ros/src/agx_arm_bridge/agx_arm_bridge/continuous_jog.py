"""Continuous velocity commands while the operator holds a button."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.continuous_jog')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import math
from agx_arm_bridge.motion_speed import positive_speed
import json
import time
from geometry_msgs.msg import TwistStamped
from control_msgs.msg import JointJog
from trajectory_msgs.msg import JointTrajectory
from std_msgs.msg import Bool, Int8, String
from std_srvs.srv import SetBool, Trigger
from agx_arm_bridge.rpy_control import rpy_angular_velocity
from agx_arm_bridge.joystick_vector import vector_command, vector_deviation, vector_twist, signature
from agx_arm_bridge.continuous_speed import directional_scale, position_velocity_hint


def speed_values(data):
    mm = positive_speed(data.get('speed_mm_s',5.), '平移速度 mm/s')
    deg = positive_speed(data.get('speed_deg_s',3.), '旋转／关节速度 °/s')
    return mm/1000.,math.radians(deg)


class ContinuousJog:
    def init_continuous(self):
        self._servo_velocity_hint = {}
        self._servo_resume_at = None
        self.stop_verifying = False
        self.continuous_active = self.continuous_starting = False
        self.servo_status = 0
        self.servo_opened_at = 0.
        self.servo_driver_active = False
        self.servo_driver_message = ''
        self.continuous_report = {}
        self.driver_report = {}
        self.servo_start = self.create_client(Trigger,'/agx_servo/start_servo')
        self.servo_unpause = self.create_client(Trigger,'/agx_servo/unpause_servo')
        self.servo_pause = self.create_client(Trigger,'/agx_servo/pause_servo')
        self.servo_driver = self.create_client(SetBool,'/servo_jog_enable')
        self.twist_pub = self.create_publisher(TwistStamped,'/agx_servo/delta_twist_cmds',1)
        self.jog_pub = self.create_publisher(JointJog,'/agx_servo/delta_joint_cmds',1)
        self.lease_pub = self.create_publisher(Bool,'/agx_servo/driver_lease',1)
        self.create_subscription(Int8,'/agx_servo/status',self._servo_status,10)
        self.create_subscription(Bool,'/feedback/servo_jog_active',self._driver_state,1)
        self.create_subscription(String,'/feedback/servo_jog_status',self._driver_message,1)
        self.create_subscription(JointTrajectory,'/agx_servo/trajectory',self._servo_output,1)
        self.create_subscription(String,'/feedback/servo_jog_diagnostics',self._driver_report,1)
        self.create_timer(.02,self._continuous_tick)

    def continuous_ready(self):
        return self.servo_start.service_is_ready() and self.servo_unpause.service_is_ready() and self.servo_driver.service_is_ready()

    def _driver_state(self, msg):
        self.servo_driver_active = msg.data
        if self.continuous_active and time.monotonic()-self.servo_opened_at > .3 and not msg.data:
            self._stop(self.servo_driver_message or '驱动保护已停止连续点动')

    def _driver_message(self, msg):
        self.servo_driver_message = msg.data

    def _servo_output(self, msg):
        self._last_servo_output_wall_ns = time.time_ns()
        self._last_servo_output_monotonic_ns = time.monotonic_ns()
        if self.continuous_active and msg.points:
            point=msg.points[0]
            horizon=point.time_from_start.sec+point.time_from_start.nanosec/1e9
            actual=dict(zip(self.joints.name,self.joints.position)) if self.joints else {}
            try:
                self._servo_velocity_hint=position_velocity_hint(msg.joint_names,point.positions,actual,horizon)
            except ValueError as exc:
                self._stop(str(exc));return
            self.continuous_report['servo_target_q']=list(point.positions)
            self.continuous_report['servo_reported_velocity']=list(point.velocities)
            self.continuous_report['target_velocity_hint']=dict(self._servo_velocity_hint)
            report = self.continuous_report
            report['output_frames'] = report.get('output_frames',0)+1
            point = msg.points[0]
            report['output_max_velocity_rad_s'] = max(report.get('output_max_velocity_rad_s',0.),max((abs(v) for v in point.velocities),default=0.))

    def _driver_report(self, msg):
        try:
            self.driver_report = json.loads(msg.data)
        except (ValueError,TypeError):
            _exception_logger.warning('continuous_jog.ContinuousJog._driver_report: exception handled (details omitted)')
            pass

    def start_continuous(self, data):
        if getattr(self, 'stop_verifying', False):
            raise ValueError('停止尚未确认，禁止启动新运动')
        self._healthy()
        if getattr(self, 'planning_sync_pending', False):
            raise ValueError('规划控制器正在对齐，请等待完成')
        if self.teach_active or self.teach_pending or self.reseed_required:
            raise ValueError('请退出示教并等待恢复')
        if self.busy or self.hold_active or self.arm_action_active or self.gripper_action_active:
            raise ValueError('已有运动或规划进行中')
        if not self.continuous_ready():
            raise ValueError('连续点动服务未就绪')
        vector = vector_command(data) if 'joystick_space' in data else None
        if vector and data['cmd'] != 'jog_start':
            raise ValueError('摇杆只能控制末端坐标')
        linear,angular = speed_values(data)
        direction = int(data.get('direction',0))
        if direction not in (-1,1):
            raise ValueError('方向无效')
        joint = str(data.get('joint','')) if data['cmd']=='joint_start' else None
        axis = int(data.get('axis',0)) if joint is None else 6
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        if joint is not None and joint not in JOINT_LIMITS or joint is None and axis not in range(6):
            raise ValueError('关节／末端轴无效')
        actual = dict(zip(self.joints.name, self.joints.position))
        if joint is None:
            for name, (lo, hi) in JOINT_LIMITS.items():
                if name not in actual or not math.isfinite(actual[name]) or not lo <= actual[name] <= hi:
                    raise ValueError('末端连续控制起点超出模型关节限位：'+name+'；请先恢复到有效姿态')
        pose = self.tcp.pose
        self.continuous_origin_p = [pose.position.x, pose.position.y, pose.position.z]
        self.continuous_origin_q = [pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w]
        self.joystick_vector = vector
        self.joystick_segment_p = list(self.continuous_origin_p)
        self.joystick_segment_q = list(self.continuous_origin_q)
        self.operation_generation += 1
        generation = self.operation_generation
        self.hold_seq = int(data['seq'])
        self.hold_joint_name,self.hold_axis,self.hold_direction = joint,axis,direction
        self.stream_linear,self.stream_angular = linear,angular
        self._servo_velocity_hint = {}
        self.hold_active = self.continuous_starting = True
        self.hold_plan_ready = False
        self.busy = 'servo_starting'
        self.hold_started_at = self.hold_heartbeat_at = time.monotonic()
        self.plan = self.plan_seq = None
        self._continuous_origin = dict(zip(self.joints.name,self.joints.position))
        self.continuous_report = {'seq':self.hold_seq,'kind':data['cmd'],'axis':axis,'joint':joint,
                                  'direction':direction,'input_frames':0,'output_frames':0,'status_codes':[]}
        self.servo_start.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_start_done(f,generation))
        self.receive({'type':'jog','state':'started','seq':self.hold_seq,'message':'按住持续移动，松开停止'})

    def _still_pressed(self, generation):
        return (generation==self.operation_generation and self.hold_active
                and not self.sequence_cancelled(self.owner,self.hold_seq)
                and time.monotonic()-self.hold_heartbeat_at <= .6)

    def hold_heartbeat(self, command):
        vector = getattr(self, 'joystick_vector', None)
        if vector and self.hold_active and int(command.get('seq', -1)) == self.hold_seq:
            try:
                new = vector_command(command)
                if new[0] != vector[0] or new[2] <= vector[2]:
                    raise ValueError('摇杆模式改变或收到过期帧，已停止')
                p,q = self._joystick_pose()
                reason = vector_deviation(self.continuous_origin_p,self.continuous_origin_q,
                    self.joystick_segment_p,self.joystick_segment_q,p,q,vector[0],vector[1])
                if reason: raise ValueError(reason)
                if signature(new[1]) != signature(vector[1]):
                    self.joystick_segment_p,self.joystick_segment_q = p,q
                self.joystick_vector = new
            except (ValueError,TypeError) as exc:
                self._stop(str(exc));return
        elif 'joystick_space' in command and self.hold_active:
            self._stop('禁止在运动中改变控制类型');return
        super().hold_heartbeat(command)
        if (self.continuous_active and self.hold_active
                and int(command.get('seq', -1)) == self.hold_seq
                and 'speed_mm_s' in command and 'speed_deg_s' in command):
            self.stream_linear, self.stream_angular = speed_values(command)

    def _servo_start_done(self, future, generation):
        if not self._still_pressed(generation):
            return
        try:
            if not future.result().success:
                raise ValueError('Servo 启动失败')
            self.servo_pause.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_paused_for_start(f,generation))
        except Exception as exc:
            _exception_logger.warning('continuous_jog.ContinuousJog._servo_start_done: exception handled (details omitted)')
            self._stop(str(exc))

    def _servo_paused_for_start(self,future,generation):
        if not self._still_pressed(generation):return
        try:
            if not future.result().success:raise ValueError('Servo 反馈同步前暂停失败')
            self._zero_velocity()
            # Humble resets smoothing filters from measured joints while paused.
            # Wait five normal 20 ms calculation cycles; never sleep the executor.
            self._servo_resume_at=time.monotonic()+.1
        except Exception as exc:
            _exception_logger.warning('continuous_jog.ContinuousJog._servo_paused_for_start: exception handled (details omitted)')
            self._stop(str(exc))

    def _servo_unpaused(self, future, generation):
        if not self._still_pressed(generation):
            return
        try:
            if not future.result().success:
                raise ValueError('Servo 恢复失败')
            self.servo_driver.call_async(SetBool.Request(data=True)).add_done_callback(lambda f:self._driver_opened(f,generation))
        except Exception as exc:
            _exception_logger.warning('continuous_jog.ContinuousJog._servo_unpaused: exception handled (details omitted)')
            self._stop(str(exc))

    def _driver_opened(self, future, generation):
        if not self._still_pressed(generation):
            self.servo_driver.call_async(SetBool.Request(data=False))
            return
        try:
            result = future.result()
            if not result.success:
                raise ValueError(result.message)
            self.continuous_starting = False
            self.continuous_active = True
            self.servo_opened_at = time.monotonic()
            self.busy = 'servoing'
            self.continuous_report['startup_ms'] = round((self.servo_opened_at-self.hold_started_at)*1000)
        except Exception as exc:
            _exception_logger.warning('continuous_jog.ContinuousJog._driver_opened: exception handled (details omitted)')
            self._stop(str(exc))

    def _zero_velocity(self):
        twist = TwistStamped()
        twist.header.frame_id = 'base_link'
        twist.header.stamp = self.get_clock().now().to_msg()
        self.twist_pub.publish(twist)
        jog = JointJog()
        jog.header = twist.header
        jog.joint_names = [f'joint{i}' for i in range(1,8)]
        jog.velocities = [0.]*7
        self.jog_pub.publish(jog)
        self.lease_pub.publish(Bool(data=False))

    def _stop(self, message='按键松开，连续移动已请求停止'):
        from agx_studio_common.stop_trace import trace_stop, trace_ack
        trace_stop(self, 'bridge_stop_dispatch', repeated=bool(getattr(self, 'stop_verifying', False)))
        # Preserve feedback already collected for this stop, including retries.
        if not getattr(self, 'stop_verifying', False):
            self.stop_check_started = time.monotonic()
            self.stop_stable_since = None
            self.stop_anchor = None
            self.stop_window = []
            self.stop_fault_reported = False
        self.stop_verifying = True
        previous_stop_futures = tuple(self.stop_futures) if getattr(self, 'stop_fault_reported', False) else ()
        continuous = getattr(self,'continuous_active',False) or getattr(self,'continuous_starting',False)
        self.continuous_active = self.continuous_starting = False
        self._servo_resume_at=None
        if continuous:
            report = self.continuous_report
            report['stop_reason'] = message
            report['duration_s'] = round(time.monotonic()-self.hold_started_at,3)
            actual = dict(zip(self.joints.name,self.joints.position)) if self.joints else {}
            origin = getattr(self,'_continuous_origin',{})
            report['actual_joint_change_deg'] = {k:round(math.degrees(v-origin[k]),4) for k,v in actual.items() if k in origin and k.startswith('joint')}
            self._zero_velocity()
            if self.servo_driver.service_is_ready():
                self.stop_futures.append(self.servo_driver.call_async(SetBool.Request(data=False)))
            if self.servo_pause.service_is_ready():
                pause_future = self.servo_pause.call_async(Trigger.Request())
                self.stop_futures.append(pause_future)
                trace_ack(self, pause_future, 'servo_pause_ack', getattr(self, 'hold_seq', None))
        if previous_stop_futures and not continuous:
            # Retry must close both motion paths, even if local flags are already false.
            if self.servo_driver.service_is_ready():
                self.stop_futures.append(self.servo_driver.call_async(SetBool.Request(data=False)))
            if self.servo_pause.service_is_ready():
                self.stop_futures.append(self.servo_pause.call_async(Trigger.Request()))
        super()._stop(message, servo_only=continuous)
        if previous_stop_futures and not continuous and all(c.service_is_ready() for c in (
                self.servo_driver, self.servo_pause, self.arm_controller_cancel,
                self.gate_service, self.stop_service)):
            fresh = tuple(f for f in self.stop_futures if f not in previous_stop_futures)
            if len(fresh) >= 5:
                self._stop_retry_batch = (previous_stop_futures, fresh)

    def _retire_superseded_stop_receipts(self):
        batch = getattr(self, '_stop_retry_batch', None)
        if not batch:return
        old, fresh = batch
        if not all(f.done() for f in fresh):return
        self._stop_retry_batch = None
        try:
            for f in fresh:
                result = f.result()
                if result is None or getattr(result, 'success', True) is not True:return
                if getattr(result, 'return_code', 0) != 0:return
        except Exception:
            _safety_logger.error('continuous_jog._retire_superseded_stop_receipts: stop acknowledgment unavailable; previous receipts retained (details omitted)')
            return
        # Fresh acknowledgments supersede only old STOP requests. No motion
        # command is accepted here; the existing fresh-position window remains mandatory.
        self.stop_futures = [f for f in self.stop_futures if f not in old]

    def pump(self):
        self._retire_superseded_stop_receipts()
        super().pump()
        if not getattr(self, 'stop_verifying', False):
            return
        now = time.monotonic()
        joints = self.joints
        valid = (joints is not None and self.joints_at > self.stop_check_started
                 and now-self.joints_at < .2 and now-self.status_at < .2
                 and not self.arm_action_active and not self.servo_driver_active
                 and not self.stop_futures)
        q = dict(zip(joints.name, joints.position)) if joints else {}
        v = dict(zip(joints.name, joints.velocity)) if joints else {}
        names = [f'joint{i}' for i in range(1, 8)]
        valid = valid and all(k in q and k in v and math.isfinite(q[k])
                              and math.isfinite(v[k]) and abs(v[k]) < .1 for k in names)
        self.continuous_report['stop_diagnostics'] = {
            'pending_acks': len(self.stop_futures),
            'joint_age_ms': round((now-self.joints_at)*1000,1),
            'status_age_ms': round((now-self.status_at)*1000,1),
            'controller_active': bool(self.arm_action_active),
            'servo_active': bool(self.servo_driver_active),
            'sample_valid': bool(valid),
            'max_speed_rad_s': max((abs(v[k]) for k in names if k in v and math.isfinite(v[k])), default=None),
            'window_samples': len(getattr(self,'stop_window',[])),
            'wait_seconds': round(now-self.stop_check_started,2)}
        if not hasattr(self, 'stop_window'):
            self.stop_window = []
        if valid:
            # Count only new feedback samples, never repeated pump invocations.
            sample = (self.joints_at, [q[k] for k in names], max(abs(v[k]) for k in names))
            if not self.stop_window or sample[0] > self.stop_window[-1][0]:
                self.stop_window.append(sample)
            while len(self.stop_window) > 1 and self.stop_window[1][0] < now-1.1:
                self.stop_window.pop(0)
            quiet = [s for s in self.stop_window if s[0] >= now-.4]
            # Fast confirmation retains the strict velocity threshold.
            fast = (len(quiet) >= 4 and quiet[-1][0]-quiet[0][0] >= .3
                    and all(s[2] < .01 for s in quiet)
                    and all(max(s[1][i] for s in quiet)-min(s[1][i] for s in quiet) <= .0005 for i in range(7)))
            # Noisy motor-speed feedback needs a full second of bounded
            # encoder positions, with fresh status and all command gates shut.
            slow = (len(self.stop_window) >= 10
                    and self.stop_window[-1][0]-self.stop_window[0][0] >= 1.
                    and all(max(s[1][i] for s in self.stop_window)-min(s[1][i] for s in self.stop_window) <= .0005 for i in range(7)))
            if fast or slow:
                self.stop_verifying = False
                from agx_studio_common.stop_trace import trace_stop
                trace_stop(self, 'feedback_standstill', window='fast' if fast else 'slow',
                           last_servo_output_wall_ns=getattr(self, '_last_servo_output_wall_ns', None),
                           last_servo_output_monotonic_ns=getattr(self, '_last_servo_output_monotonic_ns', None),
                           feedback_first_monotonic_s=(quiet if fast else self.stop_window)[0][0],
                           feedback_last_monotonic_s=(quiet if fast else self.stop_window)[-1][0])
                self.continuous_report['stop_confirm_ms'] = round((now-self.stop_check_started)*1000)
                self.receive({'type':'jog', 'state':'stopped', 'seq':self.hold_seq,
                              'message':'真实关节位置已连续稳定，停止已确认' + ('（1 秒位置窗口核验）' if not fast else '')})
                return
        else:
            self.stop_anchor = None
            self.stop_stable_since = None
            self.stop_window = []
        if now-self.stop_check_started > 1.5 and not self.stop_fault_reported:
            self.stop_fault_reported = True
            self.receive({'type':'error', 'message':'停止未确认：禁止新运动；若机械臂仍移动，请立即使用实体急停'})

    def _joystick_pose(self):
        pose = self.tcp.pose
        return ([pose.position.x,pose.position.y,pose.position.z],
                [pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w])

    def _continuous_tick(self):
        if self.continuous_starting and not self._still_pressed(self.operation_generation):
            self._stop('启动期间已松开或心跳超时，已请求停止')
            return
        if self.continuous_starting and self._servo_resume_at is not None and time.monotonic()>=self._servo_resume_at:
            self._servo_resume_at=None
            generation=self.operation_generation
            self.servo_unpause.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_unpaused(f,generation))
        if not self.continuous_active:
            return
        now = time.monotonic()
        if (not self.hold_active or self.sequence_cancelled(self.owner,self.hold_seq)
                or now-self.hold_heartbeat_at > .6
                or min(self.tcp_at,self.joints_at,self.status_at) < now-.8):
            self._stop('按键或反馈超时，连续移动已停止')
            return
        if self.hold_joint_name is None:
            from agx_arm_bridge.arm_bridge import cartesian_jog_deviation
            pose = self.tcp.pose
            p = [pose.position.x, pose.position.y, pose.position.z]
            q = [pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w]
            self.continuous_report['frame'] = 'base_link'
            self.continuous_report['actual_tcp_delta_mm'] = [round((b-a)*1000., 4) for a,b in zip(self.continuous_origin_p,p)]
            vector = getattr(self, 'joystick_vector', None)
            if vector:
                try:
                    deviation = vector_deviation(self.continuous_origin_p,self.continuous_origin_q,
                        self.joystick_segment_p,self.joystick_segment_q,p,q,vector[0],vector[1])
                except ValueError as exc:
                    self._stop(str(exc));return
            else:
                deviation = cartesian_jog_deviation(self.continuous_origin_p, self.continuous_origin_q,
                                                    p, q, self.hold_axis, self.hold_direction)
            if deviation:
                self._stop(deviation+'，连续控制已停止')
                return
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        actual = dict(zip(self.joints.name, self.joints.position))
        try:
            scale = directional_scale(actual,self._servo_velocity_hint,JOINT_LIMITS)
        except ValueError as exc:
            self._stop(str(exc));return
        if scale<=0.:
            self._stop('沿当前方向已到关节保护边界，停止并等待限位恢复');return
        # Forward the operator's requested speed directly. Servo's configured
        # signal filter and the robot model still govern physical execution;
        # application-side near-limit safety scaling may reduce the request.
        linear=self.stream_linear*scale
        angular_speed=self.stream_angular*scale
        self.continuous_report.update(limit_speed_scale=round(scale,4),applied_linear_mm_s=round(linear*1000,3),applied_angular_deg_s=round(math.degrees(angular_speed),3))
        self.lease_pub.publish(Bool(data=True))
        self.continuous_report['input_frames'] = self.continuous_report.get('input_frames',0)+1
        if self.hold_joint_name:
            msg = JointJog()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.joint_names = [self.hold_joint_name]
            msg.velocities = [self.hold_direction*angular_speed]
            self.jog_pub.publish(msg)
        else:
            msg = TwistStamped()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = 'base_link'
            vector = getattr(self, 'joystick_vector', None)
            if vector:
                try:
                    _,q = self._joystick_pose()
                    v,w = vector_twist(vector[0],vector[1],linear,angular_speed,q)
                except ValueError as exc:
                    self._stop(str(exc));return
                msg.twist.linear.x,msg.twist.linear.y,msg.twist.linear.z = v
                msg.twist.angular.x,msg.twist.angular.y,msg.twist.angular.z = w
                self.continuous_report.update(joystick_space=vector[0],joystick_axes=list(vector[1]),joystick_frame=vector[2])
            elif self.hold_axis < 3:
                setattr(msg.twist.linear,('x','y','z')[self.hold_axis],self.hold_direction*linear)
            else:
                q = self.tcp.pose.orientation
                try:
                    angular = rpy_angular_velocity((q.x,q.y,q.z,q.w),self.hold_axis-3,
                                                   self.hold_direction*angular_speed)
                except ValueError as exc:
                    self._stop(str(exc))
                    return
                msg.twist.angular.x,msg.twist.angular.y,msg.twist.angular.z = angular
            self.twist_pub.publish(msg)

    def _servo_status(self, msg):
        self.servo_status = int(msg.data)
        if self.continuous_active:
            codes = self.continuous_report.setdefault('status_codes',[])
            if self.servo_status not in codes:
                codes.append(self.servo_status)
        if self.continuous_active and time.monotonic()-self.servo_opened_at > .1 and self.servo_status in (-1,2,4,5):
            reasons={-1:'Servo 状态无效',2:'接近奇异位形',4:'碰撞保护',5:'关节限位保护'}
            self._stop(reasons[self.servo_status]+'，已停止')
