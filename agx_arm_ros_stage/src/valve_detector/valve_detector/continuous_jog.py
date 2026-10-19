"""Continuous velocity commands while the operator holds a button."""
import math
import json
import time
from geometry_msgs.msg import TwistStamped
from control_msgs.msg import JointJog
from trajectory_msgs.msg import JointTrajectory
from std_msgs.msg import Bool, Int8, String
from std_srvs.srv import SetBool, Trigger


def speed_values(data):
    mm = float(data.get('speed_mm_s',5.))
    deg = float(data.get('speed_deg_s',3.))
    if not math.isfinite(mm) or not 1 <= mm <= 10:
        raise ValueError('平移速度需为 1–10 mm/s')
    if not math.isfinite(deg) or not .5 <= deg <= 5:
        raise ValueError('旋转／关节速度需为 0.5–5°/s')
    return mm/1000.,math.radians(deg)


class ContinuousJog:
    def init_continuous(self):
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
        if self.continuous_active and msg.points:
            report = self.continuous_report
            report['output_frames'] = report.get('output_frames',0)+1
            point = msg.points[0]
            report['output_max_velocity_rad_s'] = max(report.get('output_max_velocity_rad_s',0.),max((abs(v) for v in point.velocities),default=0.))

    def _driver_report(self, msg):
        try:
            self.driver_report = json.loads(msg.data)
        except (ValueError,TypeError):
            pass

    def start_continuous(self, data):
        self._healthy()
        if self.teach_active or self.teach_pending or self.reseed_required:
            raise ValueError('请退出示教并等待恢复')
        if self.busy or self.hold_active or self.arm_action_active or self.gripper_action_active:
            raise ValueError('已有运动或规划进行中')
        if not self.continuous_ready():
            raise ValueError('连续点动服务未就绪')
        linear,angular = speed_values(data)
        direction = int(data.get('direction',0))
        if direction not in (-1,1):
            raise ValueError('方向无效')
        joint = str(data.get('joint','')) if data['cmd']=='joint_start' else None
        axis = int(data.get('axis',0)) if joint is None else 6
        from .arm_bridge import JOINT_LIMITS
        if joint is not None and joint not in JOINT_LIMITS or joint is None and axis not in range(6):
            raise ValueError('关节／末端轴无效')
        self.operation_generation += 1
        generation = self.operation_generation
        self.hold_seq = int(data['seq'])
        self.hold_joint_name,self.hold_axis,self.hold_direction = joint,axis,direction
        self.stream_linear,self.stream_angular = linear,angular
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

    def _servo_start_done(self, future, generation):
        if not self._still_pressed(generation):
            return
        try:
            if not future.result().success:
                raise ValueError('Servo 启动失败')
            self.servo_unpause.call_async(Trigger.Request()).add_done_callback(lambda f:self._servo_unpaused(f,generation))
        except Exception as exc:
            self._stop(str(exc))

    def _servo_unpaused(self, future, generation):
        if not self._still_pressed(generation):
            return
        try:
            if not future.result().success:
                raise ValueError('Servo 恢复失败')
            self.servo_driver.call_async(SetBool.Request(data=True)).add_done_callback(lambda f:self._driver_opened(f,generation))
        except Exception as exc:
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
        except Exception as exc:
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
        continuous = getattr(self,'continuous_active',False) or getattr(self,'continuous_starting',False)
        self.continuous_active = self.continuous_starting = False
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
                self.stop_futures.append(self.servo_pause.call_async(Trigger.Request()))
        super()._stop(message)

    def _continuous_tick(self):
        if not self.continuous_active:
            return
        now = time.monotonic()
        if (not self.hold_active or self.sequence_cancelled(self.owner,self.hold_seq)
                or now-self.hold_heartbeat_at > .6 or now-self.hold_started_at > 25.
                or min(self.tcp_at,self.joints_at,self.status_at) < now-.8):
            self._stop('按键或反馈超时，连续移动已停止')
            return
        self.lease_pub.publish(Bool(data=True))
        self.continuous_report['input_frames'] = self.continuous_report.get('input_frames',0)+1
        if self.hold_joint_name:
            msg = JointJog()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.joint_names = [self.hold_joint_name]
            msg.velocities = [self.hold_direction*self.stream_angular]
            self.jog_pub.publish(msg)
        else:
            msg = TwistStamped()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = 'base_link'
            vector = msg.twist.linear if self.hold_axis < 3 else msg.twist.angular
            setattr(vector,('x','y','z')[self.hold_axis%3],self.hold_direction*(self.stream_linear if self.hold_axis<3 else self.stream_angular))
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
