"""Ephemeral ROS 2 bridge executed through SSH without deploying source files.

This file lives on Windows. The launcher sends its compressed source to the
Jetson's Python interpreter as a command argument. stdin/stdout then carry
JSON commands and telemetry for the lifetime of the connection.
"""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.arm_bridge')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)

import json
from agx_studio_common.mode import load_ros_mode
from agx_studio_common.site_config import load_site
import math
from agx_arm_bridge.motion_speed import positive_speed, model_speed_limits, trajectory_speed_scale
from agx_arm_bridge import gripper_local_z, jaw_pivot, jaw_clearance
from agx_arm_bridge.relative_shortcuts import FIXED_WRIST_X, SLOW_X_ACTIONS, check_wrist_path
import queue
import sys
import threading
import time

import can
import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.executors import SingleThreadedExecutor

from action_msgs.msg import GoalStatusArray
from action_msgs.srv import CancelGoal
from agx_arm_msgs.msg import AgxArmStatus, GripperStatus
from geometry_msgs.msg import PoseStamped
from moveit_msgs.action import ExecuteTrajectory
from moveit_msgs.msg import DisplayTrajectory
from moveit_msgs.srv import GetCartesianPath, GetStateValidity
from sensor_msgs.msg import JointState
from scipy.spatial.transform import Rotation
from std_srvs.srv import Empty, SetBool
from std_msgs.msg import Bool, String
from rclpy.qos import QoSProfile, DurabilityPolicy
from pyAgxArm.protocols.can_protocol.drivers.effector.agx_gripper.default.parser import Codec
from pyAgxArm.protocols.can_protocol.msgs.effector.agx_gripper.default.transmit.arm_gripper_ctrl import ArmMsgGripperCtrl
from pyAgxArm.protocols.can_protocol.msgs.piper.default.transmit.arm_param_enquiry_and_config import ArmMsgParamEnquiryAndConfig


JOINT_LIMITS = {
    "joint1": (-2.70526, 2.70526),
    "joint2": (-1.74, 1.74),
    "joint3": (-2.75, 2.75),
    "joint4": (-1.01, 2.14),
    "joint5": (-2.75, 2.75),
    "joint6": (-0.73, 0.95),
    "joint7": (-1.5707963, 1.5707963),
}


def emit(message):
    print(json.dumps(message, ensure_ascii=False, separators=(",", ":")), flush=True)


def orientation_distance(a, b):
    dot = abs(sum(x * y for x, y in zip(a, b)))
    return 2.0 * math.acos(min(1.0, max(0.0, dot)))


def rotate_about_base(quaternion, axis, degrees):
    half = math.radians(degrees) / 2.0
    delta = [0.0, 0.0, 0.0, math.cos(half)]
    delta[axis] = math.sin(half)
    ax, ay, az, aw = delta
    bx, by, bz, bw = quaternion
    result = [aw * bx + ax * bw + ay * bz - az * by,
              aw * by - ax * bz + ay * bw + az * bx,
              aw * bz + ax * by - ay * bx + az * bw,
              aw * bw - ax * bx - ay * by - az * bz]
    size = math.sqrt(sum(value * value for value in result))
    return [value / size for value in result]


def jog_target(position, quaternion, axis, direction, step_mm, step_deg):
    target_p = list(position)
    target_q = list(quaternion)
    if axis < 3:
        target_p[axis] += direction * step_mm / 1000.0
    else:
        # The buttons denote Roll, Pitch, Yaw of tcp_link in base_link.
        # Rotating about a fixed base axis changes several Euler components.
        euler = Rotation.from_quat(target_q).as_euler('xyz')
        euler[axis - 3] += math.radians(direction * step_deg)
        target_q = Rotation.from_euler('xyz', euler).as_quat().tolist()
    return {"p": target_p, "q": target_q}


def cartesian_jog_deviation(origin_p, origin_q, current_p, current_q, axis, direction):
    """Return a stop reason if measured TCP leaves the selected Cartesian axis."""
    delta_mm = [(b - a) * 1000. for a, b in zip(origin_p, current_p)]
    origin_rpy = Rotation.from_quat(origin_q).as_euler('xyz')
    current_rpy = Rotation.from_quat(current_q).as_euler('xyz')
    delta_deg = [math.degrees(math.atan2(math.sin(b - a), math.cos(b - a)))
                 for a, b in zip(origin_rpy, current_rpy)]
    if axis < 3:
        if direction * delta_mm[axis] < -1.0:
            return '末端沿所选位置轴反向移动'
        if any(abs(value) > 2.0 for index, value in enumerate(delta_mm) if index != axis):
            return '末端偏离所选位置轴超过 2 mm'
        if any(abs(value) > 2.0 for value in delta_deg):
            return '平移时末端姿态偏差超过 2°'
    else:
        if any(abs(value) > 2.0 for value in delta_mm):
            return '调整姿态时末端位置偏差超过 2 mm'
        if direction * delta_deg[axis - 3] < -1.0:
            return '末端沿所选姿态轴反向旋转'
        if any(abs(value) > 2.0 for index, value in enumerate(delta_deg) if index != axis - 3):
            return '末端偏离所选姿态轴超过 2°'
    return None


def validate_jog_steps(step_mm, step_deg):
    mm, deg = float(step_mm), float(step_deg)
    if not math.isfinite(mm) or not .5 <= mm <= 5.:
        raise ValueError('平移步长需为 0.5–5 mm')
    if not math.isfinite(deg) or not .2 <= deg <= 2.:
        raise ValueError('旋转步长需为 0.2–2°')
    return mm, deg


def joint_target(angles, joint, direction, step_deg):
    if joint not in JOINT_LIMITS or direction not in (-1, 1):
        raise ValueError('关节或方向无效')
    step = float(step_deg)
    if not math.isfinite(step) or not .2 <= step <= 5.:
        raise ValueError('关节步长需为 0.2–5°')
    target = {k: float(angles[k]) for k in JOINT_LIMITS}
    if not all(math.isfinite(v) for v in target.values()):
        raise ValueError('关节反馈无效')
    target[joint] += direction*math.radians(step)
    lower, upper = JOINT_LIMITS[joint]
    if not lower <= target[joint] <= upper:
        raise ValueError(f'{joint} 目标超出限位，请反向调整')
    return target


class Bridge(Node):
    def emit(self, message):
        """Publish to this arm's subscriber; command-line users retain stdout."""
        sink = getattr(self, '_event_sink', None)
        (emit if sink is None else sink)(message)

    def __init__(self, *, event_sink=None):
        self._event_sink = event_sink
        super().__init__("nero_tcp_local_gui_bridge")
        self.startup_mode = load_ros_mode(self.get_logger(), strict=False)
        site = load_site()
        self.effector_type = site.effector_type
        self.arm_can_port = self.declare_parameter('arm_can_port', site.arm_can_port).value
        from dataclasses import replace
        from agx_studio_common.site_config import validate_site
        validate_site(replace(site, arm_can_port=self.arm_can_port))
        self.tcp = None
        self.joints = None
        self.control_joints = None
        self.status = None
        self.gripper_status = None
        self.gripper_max_mm = None
        self.tcp_at = 0.0
        self.joints_at = 0.0
        self.control_joints_at = 0.0
        self.status_at = 0.0
        self.gripper_at = 0.0
        self.gripper_busy = False
        self.gripper_target_mm = None
        self.gripper_final_mm = None
        self.gripper_deadline = 0.0
        self.gripper_stable_since = 0.0
        self.arm_action_active = False
        self.gripper_action_active = False
        self.busy = None
        self.operation_generation = 0
        self.client_watchdog_enabled = False
        self.client_heartbeat_at = 0.0
        self.goal_handle = None
        self.plan = None
        self.plan_seq = None
        self.plan_at = 0.0
        self.plan_start = {}
        self.verify_target = None
        self.verify_deadline = 0.0
        self.verified_since = 0.0
        self.last_telemetry = 0.0
        self.stop_futures = []
        self.hold_active = False
        self.hold_joint_name = None
        self.joint_verify_target = None
        self.hold_seq = None
        self.hold_axis = None
        self.hold_direction = 0
        self.hold_speed_mm_s = 5.0
        self.hold_speed_deg_s = 3.0
        self.hold_started_at = 0.0
        self.hold_heartbeat_at = 0.0
        self.hold_origin_p = None
        self.hold_origin_q = None
        self.hold_plan_ready = False
        self.hold_plan_ready_at = 0.0
        self.hold_terminal_segment = False
        self.preview_desired_duration = 0.0
        self.jaw_validity = self.create_client(GetStateValidity, "/check_state_validity")
        self.cartesian_service = self.create_client(GetCartesianPath, "compute_cartesian_path")
        self.execute_action = ActionClient(self, ExecuteTrajectory, "execute_trajectory")
        self.arm_controller_cancel = self.create_client(CancelGoal, "arm_controller/follow_joint_trajectory/_action/cancel_goal")
        self._planning_urdf = None
        self.create_subscription(String, '/robot_description', lambda m: setattr(self,'_planning_urdf',m.data), QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.xyz_verification_lease = self.create_publisher(Bool, '/arm/xyz_verification_lease', 10)
        self.visual_plan = self.create_publisher(DisplayTrajectory, "display_planned_path", 1)
        self.stop_service = self.create_client(Empty, "emergency_stop")
        self.gate_service = self.create_client(SetBool, "control_enable")
        self.create_subscription(PoseStamped, "feedback/tcp_pose", self._on_tcp, 10)
        self.create_subscription(JointState, "feedback/joint_states", self._on_joints, 10)
        self.create_subscription(JointState, "control/joint_states", self._on_control_joints, 10)
        self.create_subscription(AgxArmStatus, "feedback/arm_status", self._on_status, 10)
        self.create_subscription(GripperStatus, "feedback/gripper_status", self._on_gripper, 10)
        self.create_subscription(GoalStatusArray,
                                 "arm_controller/follow_joint_trajectory/_action/status",
                                 self._on_arm_action_status, 10)
        self.create_subscription(GoalStatusArray,
                                 "gripper_controller/follow_joint_trajectory/_action/status",
                                 self._on_gripper_action_status, 10)

        if self.effector_type == "agx_gripper":
            threading.Thread(target=self._load_gripper_range, daemon=True,
                             name="gripper-range-read").start()

    def _load_gripper_range(self):
        # Read-only CAN query off the ROS executor: never starve live feedback.
        # The independent boot check also asks for 0x47E. If our first
        # enquiry misses it, leave a quiet interval before one bounded retry.
        def idle():
            return (self.gripper_max_mm is None and getattr(self, "gripper_seq", None) is None
                    and not self.gripper_busy and not self.gripper_action_active
                    and getattr(self, "gripper_stream", None) is None)

        for attempt in range(2):
            if attempt:
                time.sleep(1.2)
            if not idle():
                return
            try:
                maximum = self._configured_gripper_max_mm()
            except Exception:
                if attempt:
                    self.get_logger().warning("Gripper range unavailable; retaining conservative limit")
                else:
                    self.get_logger().warning("Gripper range enquiry failed; rechecking once at startup")
                continue
            # Do not expand the live limit after a user command, including
            # a command started and completed while the CAN query was pending.
            if idle() and maximum in (70., 100.):
                self.gripper_max_mm = maximum
            return

    def _on_tcp(self, msg):
        self.tcp = msg
        self.tcp_at = time.monotonic()

    def _on_joints(self, msg):
        self.joints = msg
        self.joints_at = time.monotonic()

    def _on_control_joints(self, msg):
        self.control_joints = msg
        self.control_joints_at = time.monotonic()

    def _arm_jog_alignment(self):
        now = time.monotonic()
        if self.joints is None or self.control_joints is None or now - self.control_joints_at > 0.8:
            return False, "MoveIt 控制关节反馈未就绪"
        real = dict(zip(self.joints.name, self.joints.position))
        fake = dict(zip(self.control_joints.name, self.control_joints.position))
        for name in JOINT_LIMITS:
            if name not in real or name not in fake:
                return False, f"MoveIt 缺少 {name} 状态"
            if abs(real[name] - fake[name]) > 0.03:
                return False, f"MoveIt 的 {name} 与真机相差超过 0.03 rad"
        if "gripper" in real:
            if "gripper" not in fake or abs(real["gripper"] - fake["gripper"]) > 0.003:
                return False, "MoveIt 夹爪状态与真机开口未对齐"
        return True, ""

    def _on_status(self, msg):
        self.status = msg
        self.status_at = time.monotonic()
        abnormal = msg.arm_status != 0 or msg.err_status != 0 or any(msg.communication_status_joint)
        if abnormal and (self.hold_active or self.busy in ("executing", "verifying")):
            reason=f"机械臂驱动状态 {msg.arm_status}、故障码 {msg.err_status}，已请求停止"
            self.emit({"type": "error", "message": reason})
            self._stop(reason)

    def _on_gripper(self, msg):
        if self.effector_type == "none":
            return
        self.gripper_status = msg
        self.gripper_at = time.monotonic()

    def _on_arm_action_status(self, msg):
        self.arm_action_active = any(item.status in (1, 2, 3) for item in msg.status_list)
        executing = any(item.status in (2, 3) for item in msg.status_list)
        if any(item.status == 2 for item in msg.status_list) and not getattr(self, '_diagnostic_action_executing', False):
            from agx_studio_common.stop_trace import trace_stop
            trace_stop(self, 'planning_execution_started')
        self._diagnostic_action_executing = executing

    def _on_gripper_action_status(self, msg):
        if self.effector_type == "none":
            return
        self.gripper_action_active = any(item.status in (1, 2, 3) for item in msg.status_list)

    def _gripper_ready(self, *, allow_disabled=False):
        if self.effector_type == "none":
            raise ValueError("未安装末端执行器")
        if self.gripper_status is None or time.monotonic() - self.gripper_at > 0.8:
            raise ValueError("未收到新鲜的夹爪反馈")
        status = self.gripper_status
        # Nero JXB2 V2.0.7 bit 7 is stall protection (SDK names it homing_status).
        if status.homing_status:
            raise ValueError("夹爪堵转保护状态异常，请检查厂家诊断")
        if not allow_disabled and not status.driver_enable_status:
            raise ValueError("夹爪驱动尚未使能")
        if (status.voltage_too_low or status.motor_overheating or status.driver_overcurrent
                or status.driver_overheating or status.sensor_status or status.driver_error_status):
            raise ValueError("夹爪驱动或传感器报告故障")
        if self.status is None or time.monotonic() - self.status_at > 0.8 or self.status.err_status:
            raise ValueError("机械臂状态异常")
        return status

    @staticmethod
    def _gripper_frame(width_mm, force_n):
        command = ArmMsgGripperCtrl(value=round(width_mm * 1000.0),
                                    force=round(force_n * 1000.0),
                                    status_code=1, set_zero=0)
        data = bytes(Codec().encode_159_gripper_ctrl(command))
        return can.Message(arbitration_id=0x159, data=data, is_extended_id=False)

    def _send_gripper_can(self, width_mm, force_n):
        if self.effector_type == "none":
            raise ValueError("未安装末端执行器")
        frame = self._gripper_frame(width_mm, force_n)
        bus = can.Bus(channel=self.arm_can_port, interface="socketcan")
        try:
            bus.send(frame, timeout=0.2)
        finally:
            bus.shutdown()

    def _configured_gripper_max_mm(self):
        if self.effector_type == "none":
            raise ValueError("未安装末端执行器")
        query = ArmMsgParamEnquiryAndConfig(param_enquiry=4)
        data = bytes(Codec().encode_477_param_enquiry_and_config(query))
        bus = can.Bus(channel=self.arm_can_port, interface="socketcan",
                      can_filters=[{"can_id": 0x47E, "can_mask": 0x7FF}])
        try:
            reply = None
            for attempt in range(2):
                bus.send(can.Message(arbitration_id=0x477, data=data,
                                     is_extended_id=False), timeout=0.2)
                reply = bus.recv(timeout=0.9)
                if reply is not None and len(reply.data) >= 2 and reply.data[1] in (70, 100):
                    return float(reply.data[1])
                if attempt == 0:
                    time.sleep(1.05)  # The SDK uses a 1 s minimum enquiry interval.
        finally:
            bus.shutdown()
        detail = "NONE" if reply is None else reply.data.hex()
        raise ValueError(f"无法确认夹爪配置的最大行程（反馈 {detail}）")

    def gripper_command(self, command, *, dry_run=False):
        seq = command.get("seq")
        try:
            status = self._gripper_ready()
            if self.hold_active or self.busy is not None or self.gripper_busy:
                raise ValueError("机械臂或夹爪正忙，请停稳后再操作")
            if self.arm_action_active or self.gripper_action_active:
                raise ValueError("MoveIt 正在执行轨迹，请等待完成")
            target_mm = float(command["target_mm"])
            force_n = float(command.get("force_n", 0.5))
            current_mm = status.width * 1000.0
            if self.gripper_max_mm is None:
                try:
                    self.gripper_max_mm = self._configured_gripper_max_mm()
                except ValueError:
                    # Unknown range: permit closing, or opening only up to the
                    # previously tested 30 mm. Never infer a larger limit.
                    if target_mm > max(30.0, current_mm):
                        raise ValueError("最大行程未确认，仅允许闭合或张开到 30 mm")
            allowed_max = self.gripper_max_mm or max(30.0, current_mm)
            if not math.isfinite(target_mm) or not 0.0 <= target_mm <= allowed_max:
                raise ValueError(f"目标开口需在 0–{allowed_max:.0f} mm 内")
            if not math.isfinite(force_n) or not 0.5 <= force_n <= 1.0:
                raise ValueError("测试力度限于 0.5–1.0 N")
            if not 0.0 <= current_mm <= 100.0 or abs(target_mm - current_mm) > 5.2:
                raise ValueError("每次夹爪开合最多 5 mm，请分次调整")
            frame = self._gripper_frame(target_mm, force_n)
            if dry_run:
                self.emit({"type": "gripper", "state": "preview", "seq": seq,
                      "can_id": hex(frame.arbitration_id), "data": frame.data.hex(),
                      "target_mm": target_mm})
                return
            self.gripper_stream = None
            self._send_gripper_can(target_mm, force_n)
            self.gripper_busy = True
            self.gripper_target_mm = target_mm
            self.gripper_final_mm = None
            self.gripper_deadline = time.monotonic() + 4.0
            self.gripper_stable_since = 0.0
            self.emit({"type": "gripper", "state": "sent", "seq": seq,
                  "message": f"夹爪目标 {target_mm:.1f} mm / {force_n:.1f} N 已发送"})
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge.gripper_command: exception handled (details omitted)')
            self.emit({"type": "gripper", "state": "rejected", "seq": seq, "message": str(exc)})

    def gripper_max_command(self, command, *, dry_run=False):
        seq = command.get("seq")
        try:
            status = self._gripper_ready()
            if self.hold_active or self.busy is not None or self.gripper_busy:
                raise ValueError("机械臂或夹爪正忙，请停稳后再操作")
            if self.arm_action_active or self.gripper_action_active:
                raise ValueError("MoveIt 正在执行轨迹，请等待完成")
            if not dry_run and command.get("clearance_confirmed") is not True:
                raise ValueError("未确认夹爪空载及最大开口空间")
            maximum_mm = self._configured_gripper_max_mm()
            self.gripper_max_mm = maximum_mm
            current_mm = status.width * 1000.0
            if not 0.0 <= current_mm <= maximum_mm + 1.0:
                raise ValueError("当前夹爪开口反馈超出设备最大行程")
            if dry_run:
                self.emit({"type": "gripper", "state": "max_preview", "seq": seq,
                      "max_mm": maximum_mm, "current_mm": round(current_mm, 2)})
                return
            if current_mm >= maximum_mm - 0.8:
                self.emit({"type": "gripper", "state": "reached", "seq": seq,
                      "width_mm": round(current_mm, 2), "message": "夹爪已接近最大开口"})
                return
            self.gripper_stream = None
            next_mm = min(maximum_mm, current_mm + 5.0)
            self._send_gripper_can(next_mm, 0.5)
            self.gripper_busy = True
            self.gripper_target_mm = next_mm
            self.gripper_final_mm = maximum_mm
            self.gripper_deadline = time.monotonic() + 4.0
            self.gripper_stable_since = 0.0
            self.emit({"type": "gripper", "state": "sent", "seq": seq,
                  "message": f"开始分段张开夹爪，目标最大 {maximum_mm:.0f} mm"})
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge.gripper_max_command: exception handled (details omitted)')
            self.emit({"type": "gripper", "state": "rejected", "seq": seq, "message": str(exc)})

    def _hold_gripper(self):
        stream = getattr(self, "gripper_stream", None)
        stream_holding = bool(stream and stream.contact)
        if stream is not None:
            stream.active = False
            stream.contact = False
            if not stream.failure:
                stream.failure = "夹爪控制已被停止，请关闭再开启并回中"
            if stream.owner:
                stream.blocked_owners.add(stream.owner)
        if (self.gripper_busy or stream_holding) and self.gripper_status is not None:
            if time.monotonic() - self.gripper_at <= 0.8 and self.gripper_status.driver_enable_status:
                try:
                    self._send_gripper_can(self.gripper_status.width * 1000.0, 0.5)
                except Exception as exc:
                    _exception_logger.warning('arm_bridge.Bridge._hold_gripper: exception handled (details omitted)')
                    self.emit({"type": "error", "message": f"夹爪停止请求失败：{exc}"})
            else:
                self.emit({"type": "error", "message": "夹爪反馈过期，无法可靠保持；请使用实体急停"})
        self.gripper_busy = False
        self.gripper_target_mm = None
        self.gripper_final_mm = None

    def _healthy(self, *, recovery=False):
        now = time.monotonic()
        if now - self.tcp_at > 0.8 or now - self.joints_at > 0.8 or now - self.status_at > 0.8:
            raise ValueError("机械臂反馈超时，不能规划或执行")
        if self.status.arm_status != 0:
            label='急停' if self.status.arm_status==1 else '异常'
            raise ValueError(f'机械臂驱动处于{label}状态（arm_status={self.status.arm_status}），禁止规划和运动')
        if self.status.err_status:
            raise ValueError(f"机械臂故障码 {self.status.err_status}")
        if any(self.status.communication_status_joint):
            raise ValueError("关节通信状态异常")
        angles = dict(zip(self.joints.name, self.joints.position))
        from agx_arm_bridge.limit_recovery import MAX_RECOVERY_EXCESS
        excess = MAX_RECOVERY_EXCESS if recovery else .002
        for name, (lower, upper) in JOINT_LIMITS.items():
            value = angles.get(name)
            if value is None or not math.isfinite(value):
                raise ValueError(f"缺少有效的 {name} 反馈")
            if not lower - excess <= value <= upper + excess:
                raise ValueError(f"{name} 当前角度 {value:.4f} rad 超出模型限位")
        if any(abs(value) > 0.10 for value in self.joints.velocity):
            raise ValueError("机械臂正在运动，请停稳后重试")
        return angles

    def _target_pose(self, data):
        values = [float(value) for value in data["p"] + data["q"]]
        if len(values) != 7 or not all(math.isfinite(value) for value in values):
            raise ValueError("目标位姿不是有效数值")
        p, q = values[:3], values[3:]
        magnitude = math.sqrt(sum(value * value for value in q))
        if magnitude < 1e-6:
            raise ValueError("目标姿态四元数无效")
        q = [value / magnitude for value in q]
        actual_p = [self.tcp.pose.position.x, self.tcp.pose.position.y, self.tcp.pose.position.z]
        actual_q = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                    self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
        distance = math.dist(p, actual_p)
        angle = orientation_distance(q, actual_q)
        if not getattr(self, 'xyz_active', False) and not (
                self.hold_active and self.hold_axis < 3) and distance > 0.0501:
            raise ValueError("单次点动目标超过 50 mm，请分步移动")
        bounded_x_shortcut = (getattr(self,'xyz_active',False)
            and getattr(self,'xyz_operation',{}).get('shortcut') in ('relative_base_x90','relative_base_x_minus90',*SLOW_X_ACTIONS)
            and angle <= math.radians(90.1))
        if angle > math.radians(15.1) and not bounded_x_shortcut and not (
                self.hold_active and self.hold_axis >= 3):
            raise ValueError("单次目标姿态变化超过 15°，请分步移动")
        pose = PoseStamped()
        pose.header.frame_id = "base_link"
        pose.pose.position.x, pose.pose.position.y, pose.pose.position.z = p
        pose.pose.orientation.x, pose.pose.orientation.y, pose.pose.orientation.z, pose.pose.orientation.w = q
        return pose

    def start_hold(self, command):
        try:
            if self.hold_active or self.busy is not None:
                raise ValueError("已有运动或规划正在进行")
            if self.arm_action_active or self.gripper_action_active:
                raise ValueError("MoveIt 正在执行轨迹，请等待完成")
            aligned, reason = self._arm_jog_alignment()
            if not aligned:
                raise ValueError(reason)
            self._healthy()
            axis = int(command["axis"])
            direction = int(command["direction"])
            speed_mm_s = positive_speed(command.get("speed_mm_s", 5.0), '平移速度 mm/s')
            speed_deg_s = positive_speed(command.get("speed_deg_s", 3.0), '旋转／关节速度 °/s')
            step_mm, step_deg = validate_jog_steps(command.get('step_mm', 2.), command.get('step_deg', .5))
            if axis not in range(6) or direction not in (-1, 1):
                raise ValueError("点动方向无效")
            if not self.cartesian_service.service_is_ready() or not self.execute_action.server_is_ready():
                raise ValueError("MoveIt 规划/执行接口尚未就绪")
            now = time.monotonic()
            self.hold_active = True
            self.hold_joint_name = None
            self.joint_verify_target = None
            self.hold_seq = int(command["seq"])
            self.hold_axis = axis
            self.hold_direction = direction
            self.hold_speed_mm_s = speed_mm_s
            self.hold_speed_deg_s = speed_deg_s
            # Plan farther ahead so the controller does not brake, verify,
            # and restart in the middle of an ordinary button hold.
            self.hold_min_step_mm, self.hold_min_step_deg = step_mm, step_deg
            self.hold_step_mm = max(10.0, min(300.0, speed_mm_s * 60.0))
            self.hold_step_deg = max(5.0, min(90.0, speed_deg_s * 30.0))
            self.hold_terminal_segment = False
            self.hold_started_at = now
            self.hold_heartbeat_at = now
            self.hold_origin_p = [self.tcp.pose.position.x, self.tcp.pose.position.y,
                                  self.tcp.pose.position.z]
            self.hold_origin_q = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                                  self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
            self.emit({"type": "jog", "state": "started", "seq": self.hold_seq,
                  "message": "按住有效：正在规划连续运动轨迹"})
            self._plan_hold_trajectory()
        except Exception as exc:
            _safety_logger.error('arm_bridge.Bridge.start_hold: exception handled (details omitted)')
            self.hold_active = False
            self.emit({"type": "jog", "state": "rejected", "seq": command.get('seq'), "message": str(exc)})

    def hold_heartbeat(self, command):
        if self.hold_active and int(command.get("seq", -1)) == self.hold_seq:
            self.hold_heartbeat_at = time.monotonic()
            if self.hold_joint_name is None:
                try:
                    linear = positive_speed(command.get('speed_mm_s', self.hold_speed_mm_s))
                    angular = positive_speed(command.get('speed_deg_s', self.hold_speed_deg_s))
                    self.hold_speed_mm_s, self.hold_speed_deg_s = linear, angular
                except (TypeError, ValueError):
                    _safety_logger.error('arm_bridge.Bridge.hold_heartbeat: exception handled (details omitted)')
                    pass

    def _plan_hold_trajectory(self):
        if not self.hold_active or self.busy is not None:
            return
        now = time.monotonic()
        if now - self.hold_heartbeat_at > 1.5:
            self._stop("按键心跳中断，已停止")
            return
        if self.hold_joint_name:
            self.plan_joint_segment()
            return
        try:
            self._healthy()
            current_p = [self.tcp.pose.position.x, self.tcp.pose.position.y, self.tcp.pose.position.z]
            current_q = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                         self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
            if self.hold_axis >= 3:
                # The selected Euler angle wraps at 180 degrees. Compare
                # direction within this segment, not against the press origin.
                self.hold_origin_q = list(current_q)
            step_mm = self.hold_step_mm
            step_deg = self.hold_step_deg
            target = jog_target(current_p, current_q, self.hold_axis, self.hold_direction, step_mm, step_deg)
            self.hold_segment_duration = (step_mm/self.hold_speed_mm_s if self.hold_axis < 3
                                          else step_deg/self.hold_speed_deg_s)
            self.hold_plan_ready = False
            command = {"seq": self.hold_seq, "target": target}
            if self.hold_axis >= 3:
                # Preserve the other two Euler angles throughout the path,
                # including between the starting and final orientation.
                count = max(1, math.ceil(step_deg))
                command['waypoints'] = [self._target_pose(jog_target(
                    current_p, current_q, self.hold_axis, self.hold_direction,
                    step_mm, step_deg * index / count)).pose
                    for index in range(1, count + 1)]
            if not self.plan_target(command):
                raise ValueError(self.last_plan_error or "连续轨迹规划未启动")
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge._plan_hold_trajectory: exception handled (details omitted)')
            self._stop(f"点动停止：{exc}")

    def _retime_plan(self, desired_duration):
        trajectory = self.plan.joint_trajectory
        last = trajectory.points[-1].time_from_start
        original_duration = last.sec + last.nanosec / 1e9
        if (not math.isfinite(original_duration) or original_duration <= 0.0
):
            raise ValueError("MoveIt 轨迹时间无效或过长")
        if not math.isfinite(desired_duration) or desired_duration <= 0:
            raise ValueError("请求的轨迹时长无效")
        scale, duration = trajectory_speed_scale(trajectory, desired_duration, model_speed_limits())
        if original_duration * scale >= 2_147_483_647:
            raise ValueError("轨迹时间超出 ROS 消息可表示范围")
        for point in trajectory.points:
            old = point.time_from_start.sec + point.time_from_start.nanosec / 1e9
            nanoseconds = round(old * scale * 1e9)
            point.time_from_start.sec = nanoseconds // 1_000_000_000
            point.time_from_start.nanosec = nanoseconds % 1_000_000_000
            point.velocities = [value / scale for value in point.velocities]
            point.accelerations = [value / (scale * scale) for value in point.accelerations]
        return duration

    def preview_hold(self, command):
        """Plan a single jog segment without arming or executing motion."""
        try:
            self._healthy()
            axis, direction = int(command["axis"]), int(command["direction"])
            if axis not in range(6) or direction not in (-1, 1):
                raise ValueError("点动方向无效")
            position = [self.tcp.pose.position.x, self.tcp.pose.position.y,
                        self.tcp.pose.position.z]
            orientation = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                           self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
            target = jog_target(position, orientation, axis, direction,
                                float(command.get("step_mm", 2.0)),
                                float(command.get("step_deg", 1.0)))
            speed_mm_s = command.get("speed_mm_s")
            speed_deg_s = command.get("speed_deg_s")
            if speed_mm_s is not None or speed_deg_s is not None:
                speed = positive_speed(speed_mm_s if axis < 3 else speed_deg_s)
                if speed <= 0.0:
                    raise ValueError("速度必须大于零")
                self.preview_desired_duration = (float(command.get("step_mm", 2.0)) / speed
                                                 if axis < 3 else float(command.get("step_deg", 1.0)) / speed)
            self.plan_target({"seq": int(command["seq"]), "target": target})
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge.preview_hold: exception handled (details omitted)')
            self.emit({"type": "plan", "ok": False, "seq": command.get("seq"), "message": str(exc)})

    def plan_target(self, command):
        seq = int(command["seq"])
        try:
            self.last_plan_error = None
            if self.busy is not None:
                raise ValueError("已有规划或运动在进行")
            self._healthy()
            target = self._target_pose(command["target"])
            if not self.cartesian_service.service_is_ready():
                raise ValueError("MoveIt 笛卡尔规划服务尚未就绪")
            self.plan = None
            self.plan_seq = None
            self.busy = "planning"
            self.operation_generation += 1
            generation = self.operation_generation
            request = GetCartesianPath.Request()
            request.header.frame_id = "base_link"
            request.start_state.is_diff = True
            # Use the same fresh measured state as the TCP target. Do not let
            # the planning scene's cached state determine the jog start.
            request.start_state.joint_state = self.joints
            request.group_name = "arm"
            request.link_name = "tcp_link"
            request.waypoints = command.get('waypoints', [target.pose])
            request.max_step = 0.001
            if getattr(self,'xyz_active',False):
                from agx_arm_bridge.xyz_move import xyz_sampling_step
                self.xyz_sample_step = xyz_sampling_step(self.xyz_operation['speed_mm_s'])
                request.max_step = self.xyz_sample_step
                self.xyz_operation.update(sample_step_mm=request.max_step*1000,sample_period_s=.1)
            request.jump_threshold = 0.0
            request.avoid_collisions = True
            request.max_velocity_scaling_factor = 1.0
            request.max_acceleration_scaling_factor = 1.0
            future = self.cartesian_service.call_async(request)
            if (getattr(self, 'xyz_active', False)
                    and self.xyz_operation.get('shortcut') == jaw_pivot.ACTION):
                future.add_done_callback(lambda done: jaw_clearance.refine(
                    self, done, seq, command["target"], generation, JOINT_LIMITS))
            else:
                future.add_done_callback(lambda done: self._plan_result(done, seq, command["target"], generation))
            self.emit({"type": "progress", "message": "正在检查末端直线路径…"})
            return True
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge.plan_target: exception handled (details omitted)')
            self.busy = None
            self.preview_desired_duration = 0.0
            self.last_plan_error = str(exc)
            self.emit({"type": "plan", "ok": False, "seq": seq, "message": str(exc)})
            return False

    def _plan_result(self, future, seq, target, generation):
        if generation != self.operation_generation or self.busy != "planning":
            return
        self.busy = None
        try:
            result = future.result()
            from agx_arm_bridge.cartesian_diagnostics import checked_fraction, cartesian_failure
            checked_fraction(result.fraction)
            if (getattr(self, 'xyz_active', False)
                    and self.xyz_operation.get('shortcut') in (FIXED_WRIST_X, gripper_local_z.ACTION)):
                path = getattr(getattr(result, 'solution', None), 'joint_trajectory', None)
                name = '夹爪自转' if self.xyz_operation['shortcut'] == gripper_local_z.ACTION else '固定手腕旋转'
                check_wrist_path(path, JOINT_LIMITS, result.fraction, name)
            if (getattr(self,'xyz_active',False) and self.xyz_operation.get('shortcut') in SLOW_X_ACTIONS
                    and result.fraction < .999999):
                if self.xyz_operation['shortcut'] == jaw_pivot.ACTION:
                    raise ValueError(f'夹指中心固定旋转完整路径不可达（{result.fraction:.1%}），未执行运动')
                raise ValueError('基座 X −90° / Z −60 mm 完整路径不可达，未执行运动')
            is_hold = self.hold_active and seq == self.hold_seq
            trajectory = result.solution.joint_trajectory
            if is_hold and result.fraction < 0.999 and result.error_code.val == 1 and len(trajectory.points) >= 2:
                if not self._planning_urdf:
                    raise ValueError('尚未收到规划模型，禁止执行')
                from agx_arm_bridge.xyz_path_geometry import tcp_fk
                endpoint = tcp_fk(dict(zip(trajectory.joint_names,
                                           trajectory.points[-1].positions)), self._planning_urdf)
                reached_p = endpoint[:3, 3].tolist()
                reached_q = Rotation.from_matrix(endpoint[:3, :3]).as_quat().tolist()
                if self.hold_axis < 3:
                    current_axis = getattr(self.tcp.pose.position,
                                           ('x', 'y', 'z')[self.hold_axis])
                    progress = self.hold_direction * (
                        reached_p[self.hold_axis] - current_axis) * 1000.0
                    minimum = self.hold_min_step_mm
                    speed = self.hold_speed_mm_s
                else:
                    current_q = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                                 self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
                    progress = math.degrees(orientation_distance(current_q, reached_q))
                    minimum = self.hold_min_step_deg
                    speed = self.hold_speed_deg_s
                if progress >= minimum:
                    target = {'p': reached_p, 'q': reached_q}
                    self.hold_segment_duration = progress / speed
                    self.hold_terminal_segment = True
            if is_hold and result.fraction < 0.999 and not self.hold_terminal_segment:
                if self.hold_axis < 3 and self.hold_step_mm > self.hold_min_step_mm:
                    self.hold_step_mm = max(self.hold_min_step_mm, self.hold_step_mm / 2.0)
                    self._plan_hold_trajectory()
                    return
                if self.hold_axis >= 3 and self.hold_step_deg > self.hold_min_step_deg:
                    self.hold_step_deg = max(self.hold_min_step_deg, self.hold_step_deg / 2.0)
                    self._plan_hold_trajectory()
                    return
            if result.error_code.val != 1 or (result.fraction < 0.999 and not (is_hold and self.hold_terminal_segment)):
                detail = cartesian_failure(result, JOINT_LIMITS)
                if getattr(self, 'xyz_active', False):
                    self.xyz_operation['planning_failure'] = detail
                raise ValueError(detail['message'])
            if not trajectory.points:
                raise ValueError("MoveIt 返回空轨迹")
            # In this MoveIt build, GetCartesianPath.response.start_state is
            # populated with the path's final state. The first trajectory
            # point is the actual execution start and must be used for the
            # pre-execution drift check.
            self.plan_start = dict(zip(trajectory.joint_names, trajectory.points[0].positions))
            actual = dict(zip(self.joints.name, self.joints.position))
            start_diff = {
                name: round(math.degrees(value - actual[name]), 3)
                for name, value in self.plan_start.items()
                if name in JOINT_LIMITS and name in actual
            }
            max_excursion = 0.0
            for point in trajectory.points:
                for name, value in zip(trajectory.joint_names, point.positions):
                    if name in self.plan_start:
                        max_excursion = max(max_excursion, abs(value - self.plan_start[name]))
            if is_hold:
                from agx_arm_bridge.xyz_move import validate_xyz_joint_path
                from agx_arm_bridge.xyz_path_geometry import validate_tcp_interpolation, validate_rpy_jog_interpolation
                validate_xyz_joint_path(trajectory, JOINT_LIMITS, enforce_sample_jump=False)
                if self.hold_axis < 3:
                    validate_tcp_interpolation(trajectory, target, self._planning_urdf)
                else:
                    validate_rpy_jog_interpolation(trajectory, self.hold_axis,
                                                    self._planning_urdf)
            elif getattr(self, 'xyz_active', False):
                from agx_arm_bridge.xyz_move import validate_xyz_joint_path
                validate_xyz_joint_path(trajectory, JOINT_LIMITS, self.xyz_sample_step, enforce_sample_jump=False)
            elif max_excursion > math.radians(20.0):
                raise ValueError(f"规划关节偏转 {math.degrees(max_excursion):.1f}° 过大，请减小步长")
            self.plan = result.solution
            self.plan_seq = seq
            self.plan_at = time.monotonic()
            self.verify_target = target
            end_time = trajectory.points[-1].time_from_start
            duration_s = end_time.sec + end_time.nanosec / 1e9
            if self.hold_active and seq == self.hold_seq:
                desired = self.hold_segment_duration
                duration_s = self._retime_plan(desired)
            elif self.preview_desired_duration > 0.0:
                duration_s = self._retime_plan(self.preview_desired_duration)
            self.preview_desired_duration = 0.0
            if getattr(self,'xyz_active',False) and self.xyz_operation.get('shortcut') in SLOW_X_ACTIONS:
                from agx_arm_bridge.base_x_lower import MAX_JOINT_SPEED_DEG_S, retime
                speed = MAX_JOINT_SPEED_DEG_S
                if self.xyz_operation['shortcut'] == gripper_local_z.ACTION:
                    speed = self.xyz_operation.get('speed_deg_s', speed)
                duration_s = retime(trajectory, actual, JOINT_LIMITS, model_speed_limits(), speed_deg_s=speed)
            if getattr(self,'xyz_active',False):
                from agx_arm_bridge.xyz_move import xyz_joint_velocity_limits
                validate_xyz_joint_path(trajectory, JOINT_LIMITS, self.xyz_sample_step, xyz_joint_velocity_limits(), enforce_sample_jump=False)
                from agx_arm_bridge.xyz_path_geometry import validate_tcp_interpolation
                if self.xyz_operation.get('shortcut') == gripper_local_z.ACTION:
                    report = gripper_local_z.validate_path(trajectory, target, self._planning_urdf)
                elif self.xyz_operation.get('shortcut') == jaw_pivot.ACTION:
                    jaw_pivot.check_joint_clearance(trajectory, JOINT_LIMITS)
                    report = jaw_pivot.validate_path(trajectory, target, self._planning_urdf)
                elif self.xyz_operation.get('shortcut') == 'relative_base_x_minus90_z_minus60':
                    from agx_arm_bridge.base_x_lower import validate_path
                    report=validate_path(trajectory,target,self._planning_urdf)
                elif self.xyz_operation.get('shortcut') in ('relative_base_x90','relative_base_x_minus90', FIXED_WRIST_X):
                    from agx_arm_bridge.relative_shortcuts import validate_x_path
                    direction = 1 if self.xyz_operation['shortcut'] == 'relative_base_x90' else -1
                    report = validate_x_path(trajectory, target, self._planning_urdf, direction)
                else:
                    report=validate_tcp_interpolation(trajectory,target,self._planning_urdf)
                self.xyz_operation.update(path_validation=report)
            display = DisplayTrajectory()
            display.model_id = "agx_arm"
            display.trajectory_start.joint_state.name = list(self.plan_start)
            display.trajectory_start.joint_state.position = list(self.plan_start.values())
            display.trajectory = [self.plan]
            self.visual_plan.publish(display)
            self.emit({"type": "plan", "ok": True, "seq": seq,
                  "points": len(trajectory.points),
                  "duration_s": round(duration_s, 3),
                  "start_joints": len([name for name in self.plan_start if name in JOINT_LIMITS]),
                  "max_joint_deg": round(math.degrees(max_excursion), 1),
                  "start_diff_deg": start_diff})
            if self.hold_active and seq == self.hold_seq:
                self.hold_plan_ready = True
                self.hold_plan_ready_at = time.monotonic()
        except Exception as exc:
            _safety_logger.error('arm_bridge.Bridge._plan_result: exception handled (details omitted)')
            self.plan = None
            self.plan_seq = None
            self.last_plan_error = str(exc)
            self.preview_desired_duration = 0.0
            self.emit({"type": "plan", "ok": False, "seq": seq, "message": str(exc)})
            if self.hold_active:
                self._stop(f"点动规划失败：{exc}")

    def _check_execution_start(self, seq):
        if self.busy is not None:
            raise ValueError("已有规划或运动在进行")
        actual = self._healthy()
        if self.plan is None or self.plan_seq != seq:
            raise ValueError("目标已改变，请重新规划")
        if time.monotonic() - self.plan_at > 30.0:
            raise ValueError("规划超过 30 秒，请重新规划")
        if not self.execute_action.server_is_ready():
            raise ValueError("MoveIt execute_trajectory 尚未就绪")
        offsets = [abs(actual[name] - position) for name, position in self.plan_start.items()
                   if name in JOINT_LIMITS and name in actual]
        if len(offsets) != 7 or max(offsets) > 0.008:
            deviation = math.degrees(max(offsets)) if offsets else float("nan")
            raise ValueError(f"机械臂相对轨迹起点偏离 {deviation:.2f}°，请重新规划")
        return math.degrees(max(offsets))

    def execute_plan(self, command):
        seq = int(command["seq"])
        try:
            self._check_execution_start(seq)
            goal = ExecuteTrajectory.Goal()
            goal.trajectory = self.plan
            self.busy = "executing"
            self.operation_generation += 1
            generation = self.operation_generation
            future = self.execute_action.send_goal_async(goal)
            future.add_done_callback(lambda done: self._execute_accepted(done, generation))
            self.emit({"type": "progress", "message": "执行轨迹中，保持现场可急停"})
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge.execute_plan: exception handled (details omitted)')
            self.emit({"type": "execute", "ok": False, "message": str(exc)})

    def _execute_accepted(self, future, generation):
        try:
            handle = future.result()
            if generation != self.operation_generation:
                if handle.accepted:
                    self.stop_futures.append(handle.cancel_goal_async())
                return
            if not handle.accepted:
                raise ValueError("控制器拒绝执行")
            if self.busy != "executing":
                self.stop_futures.append(handle.cancel_goal_async())
                return
            self.goal_handle = handle
            handle.get_result_async().add_done_callback(lambda done: self._execute_result(done, generation))
        except Exception as exc:
            _safety_logger.error('arm_bridge.Bridge._execute_accepted: exception handled (details omitted)')
            if generation != self.operation_generation:
                return
            self.busy = None
            self.emit({"type": "execute", "ok": False, "message": str(exc)})
            if self.hold_active:
                self._stop(f"点动执行失败：{exc}")

    def _execute_result(self, future, generation):
        if generation != self.operation_generation or self.busy != "executing":
            return
        self.goal_handle = None
        try:
            result = future.result().result
            if result.error_code.val != 1:
                raise ValueError(f"轨迹执行失败，MoveIt 错误码 {result.error_code.val}")
            self.busy = "verifying"
            self.verify_deadline = time.monotonic() + 15.0
            self.verified_since = 0.0
            self.emit({"type": "progress", "message": "控制器已结束，等待真实 TCP 到位…"})
        except Exception as exc:
            _exception_logger.warning('arm_bridge.Bridge._execute_result: exception handled (details omitted)')
            self.busy = None
            self.emit({"type": "execute", "ok": False, "message": str(exc)})
            if self.hold_active:
                self._stop(f"点动执行失败：{exc}")

    def _stop(self, message="已请求取消轨迹并保持当前关节位置", *, servo_only=False):
        self.xyz_verification_lease.publish(Bool(data=False))
        self.operation_generation += 1
        was_holding = self.hold_active
        hold_seq = self.hold_seq
        self._hold_gripper()
        self.hold_active = False
        self.hold_joint_name = None
        self.joint_verify_target = None
        self.hold_plan_ready = False
        self.hold_terminal_segment = False
        self.preview_desired_duration = 0.0
        if self.goal_handle is not None and not servo_only:
            self.stop_futures.append(self.goal_handle.cancel_goal_async())
        if not servo_only and self.arm_controller_cancel.service_is_ready():
            # ExecuteTrajectory cancellation alone may not preempt its child
            # controller goal. Stop the arm controller as well as the hardware.
            self.stop_futures.append(self.arm_controller_cancel.call_async(CancelGoal.Request()))
        self.goal_handle = None
        self.busy = None
        self.plan = None
        self.plan_seq = None
        if not servo_only and self.gate_service.service_is_ready():
            self.stop_futures.append(self.gate_service.call_async(SetBool.Request(data=False)))
        if not servo_only and self.stop_service.service_is_ready():
            self.stop_futures.append(self.stop_service.call_async(Empty.Request()))
        if was_holding:
            self.emit({"type": "jog", "state": "stopped", "seq": hold_seq, "message": message})
        else:
            self.emit({"type": "stopped", "message": message})

    def pump(self):
        now = time.monotonic()
        if (self.client_watchdog_enabled and (self.hold_active or self.gripper_busy
                or self.busy in ("executing", "verifying"))
                and now - self.client_heartbeat_at > 0.8):
            self._stop("网页控制心跳超时，已请求停止")
        if self.stop_futures:
            self.stop_futures = [future for future in self.stop_futures if not future.done()]
        from agx_arm_bridge.gripper_stream import tick as tick_gripper_stream
        tick_gripper_stream(self, now)
        if self.gripper_busy and not getattr(getattr(self, "gripper_stream", None), "active", False):
            try:
                status = self._gripper_ready()
                if now > self.gripper_deadline:
                    raise TimeoutError("4 秒内未到达目标开口")
                error_mm = abs(status.width * 1000.0 - self.gripper_target_mm)
                if error_mm < 0.8:
                    if self.gripper_stable_since == 0.0:
                        self.gripper_stable_since = now
                    elif now - self.gripper_stable_since > 0.2:
                        if (self.gripper_final_mm is not None
                                and self.gripper_target_mm < self.gripper_final_mm - 0.5):
                            next_mm = min(self.gripper_final_mm, self.gripper_target_mm + 5.0)
                            self._send_gripper_can(next_mm, 0.5)
                            self.gripper_target_mm = next_mm
                            self.gripper_deadline = now + 4.0
                            self.gripper_stable_since = 0.0
                            self.emit({"type": "gripper", "state": "progress",
                                  "width_mm": round(status.width * 1000.0, 2),
                                  "message": f"夹爪已到 {status.width * 1000.0:.1f} mm，继续到 {next_mm:.1f} mm"})
                        else:
                            self.gripper_busy = False
                            self.gripper_final_mm = None
                            self.emit({"type": "gripper", "state": "reached",
                                  "width_mm": round(status.width * 1000.0, 2),
                                  "message": f"夹爪实测开口 {status.width * 1000.0:.2f} mm"})
                else:
                    self.gripper_stable_since = 0.0
            except Exception as exc:
                _exception_logger.warning('arm_bridge.Bridge.pump: exception handled (details omitted)')
                self._hold_gripper()
                self.emit({"type": "gripper", "state": "failed", "message": str(exc)})
        if self.hold_active:
            if now - self.hold_heartbeat_at > 1.5:
                self._stop("按键心跳中断，已停止")
            elif (now - self.tcp_at > 0.8 or now - self.joints_at > 0.8
                  or now - self.status_at > 0.8):
                self._stop("机械臂反馈超时，已停止")
            elif (self.hold_joint_name is None
                  and not getattr(self, 'continuous_active', False)
                  and not getattr(self, 'continuous_starting', False)):
                current_p = [self.tcp.pose.position.x, self.tcp.pose.position.y,
                             self.tcp.pose.position.z]
                current_q = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                             self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
                if self.hold_origin_p is None or self.hold_origin_q is None:
                    deviation = '点动起始位姿缺失'
                else:
                    deviation = cartesian_jog_deviation(self.hold_origin_p, self.hold_origin_q,
                                                        current_p, current_q,
                                                        self.hold_axis, self.hold_direction)
                if deviation:
                    self._stop(deviation + '，已停止')
        if (self.hold_active and self.hold_plan_ready and self.busy is None
                and now - self.hold_plan_ready_at >= 0.15
                and self.hold_heartbeat_at > self.hold_plan_ready_at):
            self.hold_plan_ready = False
            self.execute_plan({"seq": self.hold_seq})
            if self.busy != "executing":
                self._stop("点动执行前检查未通过")
        if self.busy == "verifying":
            if now > self.verify_deadline:
                self.busy = None
                target = self.verify_target or {}
                error = '反馈缺失'
                if self.tcp is not None and target.get('p') and target.get('q'):
                    p = self.tcp.pose.position; q = self.tcp.pose.orientation
                    error = '位置误差 %.2f mm，姿态误差 %.2f°' % (
                        math.dist([p.x,p.y,p.z],target['p'])*1000,
                        math.degrees(orientation_distance([q.x,q.y,q.z,q.w],target['q'])))
                self.emit({"type": "execute", "ok": False,
                      "message": "控制器结束，15 秒核验未到位："+error})
                if self.hold_active:
                    self._stop("点动目标未实际到位")
            elif self.tcp is not None and self.joints is not None:
                target = self.verify_target
                current_p = [self.tcp.pose.position.x, self.tcp.pose.position.y,
                             self.tcp.pose.position.z]
                target_p = target["p"]
                current_q = [self.tcp.pose.orientation.x, self.tcp.pose.orientation.y,
                             self.tcp.pose.orientation.z, self.tcp.pose.orientation.w]
                position_tolerance = min(.0008, self.hold_step_mm*.0004) if self.hold_active and self.hold_axis < 3 else .005
                angle_tolerance = math.radians(min(.2, self.hold_step_deg*.4) if self.hold_active and self.hold_axis >= 3 else 5.)
                if getattr(self,'xyz_active',False):
                    position_tolerance=self.xyz_position_tolerance
                    angle_tolerance=math.radians(.5)
                joint_reached = None
                if self.joint_verify_target:
                    actual = dict(zip(self.joints.name, self.joints.position))
                    tolerance = math.radians(min(.15, self.hold_step_deg*.4))
                    joint_reached = all(k in actual and abs(actual[k]-v) < tolerance for k,v in self.joint_verify_target.items())
                pose_reached = (math.dist(current_p, target_p) < position_tolerance
                        and orientation_distance(current_q, target["q"]) < angle_tolerance
                        )
                if (pose_reached and getattr(self, 'xyz_active', False)
                        and self.xyz_operation.get('shortcut') in (jaw_pivot.ACTION, gripper_local_z.ACTION)):
                    error = jaw_pivot.center_error(current_p, current_q, target)
                    self.xyz_operation['jaw_center_error_mm'] = round(error * 1000, 3)
                    pose_reached = error <= jaw_pivot.MAX_DRIFT_M
                if (now-self.tcp_at < .8 and now-self.joints_at < .8
                        and (joint_reached if joint_reached is not None else pose_reached)
                        and all(abs(value) < 0.025 for value in self.joints.velocity)):
                    if self.verified_since == 0.0:
                        self.verified_since = now
                    elif now - self.verified_since > 0.4:
                        self.busy = None
                        self.plan = None
                        if self.hold_active:
                            if self.hold_terminal_segment:
                                self._stop('已到达当前方向的可达边界')
                            else:
                                # The operator's heartbeat remains mandatory
                                # for every new segment.
                                self._plan_hold_trajectory()
                        else:
                            from agx_studio_common.stop_trace import trace_stop
                            trace_stop(self, 'feedback_standstill', kind='planning')
                            self.emit({"type": "execute", "ok": True, "message": "真实末端已到达目标附近"})
                else:
                    self.verified_since = 0.0
        # A bounded lease for the supervised XYZ final-target settling stage.
        self.xyz_verification_lease.publish(Bool(data=bool(
            getattr(self,'xyz_active',False) and self.busy in ('executing','verifying')
            and now-getattr(self,'xyz_heartbeat_at',0.0) < 1.5
            and now-self.tcp_at < .8 and now-self.joints_at < .8
            and self.status is not None and self.status.err_status == 0)))
        if now - self.last_telemetry < 0.2:
            return
        self.last_telemetry = now
        pose = self.tcp.pose if self.tcp else None
        jog_aligned, jog_block_reason = self._arm_jog_alignment()
        self.emit({
            "type": "telemetry",
            "fresh": now - self.tcp_at < 0.8 and now - self.joints_at < 0.8,
            "p": [pose.position.x, pose.position.y, pose.position.z] if pose else None,
            "q": [pose.orientation.x, pose.orientation.y, pose.orientation.z,
                  pose.orientation.w] if pose else None,
            "joints": dict(zip(self.joints.name, self.joints.position)) if self.joints else {},
            "velocity": list(self.joints.velocity) if self.joints else [],
            "error": int(self.status.err_status) if self.status else None,
            "busy": self.busy,
            "holding": self.hold_active,
            "hold_axis": self.hold_axis if self.hold_active else None,
            "stop_pending": bool(self.stop_futures),
            "controller_active": self.arm_action_active or self.gripper_action_active,
            "arm_jog_ready": jog_aligned,
            "arm_jog_reason": jog_block_reason,
            "gripper": ({"width_mm": round(self.gripper_status.width * 1000.0, 3),
                         "max_mm": self.gripper_max_mm,
                         "force_n": round(self.gripper_status.force, 3),
                         "enabled": self.gripper_status.driver_enable_status,
                         "homed": self.gripper_status.homing_status,
                         "fault": bool(self.gripper_status.voltage_too_low
                                       or self.gripper_status.motor_overheating
                                       or self.gripper_status.driver_overcurrent
                                       or self.gripper_status.driver_overheating
                                       or self.gripper_status.sensor_status
                                       or self.gripper_status.driver_error_status),
                         "fresh": now - self.gripper_at < 0.8,
                         "busy": self.gripper_busy,
                         "stream_owner": getattr(getattr(self, "gripper_stream", None), "owner", None),
                         "stream_error": getattr(getattr(self, "gripper_stream", None), "failure", ""),
                         "stream_target_mm": getattr(getattr(self, "gripper_stream", None), "last_sent_target", None),
                         "stream_frames_sent": getattr(getattr(self, "gripper_stream", None), "frames_sent", 0),
                         "grasp_holding": getattr(getattr(self, "gripper_stream", None), "contact", False)}
                        if self.gripper_status else None),
            "moveit": self.cartesian_service.service_is_ready() and self.execute_action.server_is_ready(),
        })


def read_commands(inbox):
    try:
        for line in sys.stdin:
            try:
                inbox.put(json.loads(line))
            except json.JSONDecodeError:
                emit({"type": "error", "message": "收到无效控制指令"})
    finally:
        inbox.put({"cmd": "shutdown"})


def main():
    rclpy.init()
    node = Bridge()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    inbox = queue.Queue()
    threading.Thread(target=read_commands, args=(inbox,), daemon=True).start()
    emit({"type": "hello", "message": "Nero ROS2 桥已连接（未下发运动）"})
    running = True
    try:
        while running and rclpy.ok():
            executor.spin_once(timeout_sec=0.05)
            while not inbox.empty():
                command = inbox.get_nowait()
                operation = command.get("cmd")
                if operation == "client_watchdog":
                    node.client_watchdog_enabled = True
                    node.client_heartbeat_at = time.monotonic()
                elif operation == "client_heartbeat":
                    node.client_heartbeat_at = time.monotonic()
                elif operation == "plan":
                    node.plan_target(command)
                elif operation == "check_execute":
                    try:
                        deviation = node._check_execution_start(int(command["seq"]))
                        emit({"type": "execute_check", "ok": True,
                              "start_deviation_deg": round(deviation, 3)})
                    except Exception as exc:
                        _exception_logger.warning('arm_bridge.main: exception handled (details omitted)')
                        emit({"type": "execute_check", "ok": False, "message": str(exc)})
                elif operation == "execute":
                    node.execute_plan(command)
                elif operation == "jog_start":
                    node.start_hold(command)
                elif operation == "jog_preview":
                    node.preview_hold(command)
                elif operation == "jog_heartbeat":
                    node.hold_heartbeat(command)
                elif operation == "jog_stop":
                    node._stop("按键松开，已请求停止并保持当前关节")
                elif operation == "gripper_command":
                    node.gripper_command(command)
                elif operation == "gripper_preview":
                    node.gripper_command(command, dry_run=True)
                elif operation == "gripper_max":
                    node.gripper_max_command(command)
                elif operation == "gripper_max_preview":
                    node.gripper_max_command(command, dry_run=True)
                elif operation == "stop":
                    node._stop()
                elif operation == "shutdown":
                    if node.hold_active or node.gripper_busy or node.busy in ("executing", "verifying"):
                        node._stop()
                    deadline = time.monotonic() + 2.0
                    while node.stop_futures and time.monotonic() < deadline:
                        executor.spin_once(timeout_sec=0.05)
                        node.stop_futures = [future for future in node.stop_futures if not future.done()]
                    running = False
                    break
            node.pump()
    finally:
        executor.remove_node(node)
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
