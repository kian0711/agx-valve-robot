#!/usr/bin/env python3
# -*-coding:utf8-*-
from typing import TYPE_CHECKING
import time
from agx_studio_common.feedback_fault import feedback_recovery_required, record_feedback_loss
import rclpy
import math
import yaml
from pathlib import Path
from ament_index_python.packages import get_package_share_directory
import re
from .mode_logging import log_startup
import threading
import json
from typing import Optional
from pyAgxArm import (
    create_agx_arm_config,
    AgxArmFactory,
    ArmModel,
    PiperFW,
    resolve_firmware_profile,
)
from rclpy.node import Node
from sensor_msgs.msg import JointState
from builtin_interfaces.msg import Time
from std_srvs.srv import SetBool, Empty
from std_msgs.msg import Bool, String
from trajectory_msgs.msg import JointTrajectory
from agx_arm_ctrl.servo_guard import (
    CONTINUOUS_FEEDBACK_LEASH_RAD, validate_servo_stream_setpoint,
    intersect_position_limits, anchored_servo_stream_target,
)
from agx_arm_ctrl.teach_guard import check_leader_still
from agx_arm_ctrl.rolling_segment import RollingSegment
from agx_arm_ctrl.servo_reversal_filter import ServoVelocityFilter
from geometry_msgs.msg import Pose, PoseStamped, PoseArray, TwistStamped
from scipy.spatial.transform import Rotation as R

from agx_arm_msgs.msg import (
    AgxArmStatus,
    GripperStatus,
    HandStatus,
    HandCmd,
    HandPositionTimeCmd,
    MoveMITMsg,
)
from agx_arm_ctrl.effector import (
    AgxGripperWrapper,
    Revo2ProWrapper,
    Revo2TouchWrapper,
    Revo2Wrapper,
)

GRIPPER_JOINT_NAME = "gripper"

REVO2_FINGER_CONFIG = [
    # (joint_name, attribute_name, max_angle)
    ("thumb_metacarpal_joint", "thumb_base", 1.57),
    ("thumb_proximal_joint", "thumb_tip", 1.03),
    ("index_proximal_joint", "index_finger", 1.41),
    ("middle_proximal_joint", "middle_finger", 1.41),
    ("ring_proximal_joint", "ring_finger", 1.41),
    ("pinky_proximal_joint", "pinky_finger", 1.41),
]

REVO2_LEFT_HAND_JOINT_NAMES = [f"left_{suffix}" for suffix, _, _ in REVO2_FINGER_CONFIG]
REVO2_RIGHT_HAND_JOINT_NAMES = [f"right_{suffix}" for suffix, _, _ in REVO2_FINGER_CONFIG]
REVO2_HAND_JOINT_NAMES = REVO2_LEFT_HAND_JOINT_NAMES + REVO2_RIGHT_HAND_JOINT_NAMES

REVO2_HAND_JOINT_TO_FINGER_ATTR = {
    f"{prefix}{suffix}": (attr, max_angle)
    for prefix in ("left_", "right_")
    for suffix, attr, max_angle in REVO2_FINGER_CONFIG
}

REVO2_FINGER_POSITION_MAX = {
    "thumb_base": 100,
    "thumb_tip": 79.8,
    "index_finger": 100,
    "middle_finger": 100,
    "ring_finger": 100,
    "pinky_finger": 100,
}

REVO2_BRIDGE_FINGER_POSITION_MAX = {
    "thumb_base": 889,
    "thumb_tip": 478,  # 599
    "index_finger": 809,
    "middle_finger": 809,
    "ring_finger": 809,
    "pinky_finger": 809,
}


if TYPE_CHECKING:
    from pyAgxArm.api.agx_arm_factory import PiperCanDefaultConfig


class AgxArmRosNode(Node):
    publication_evidence = None

    def __init__(self, *, collect_feedback_evidence=False):
        super().__init__("agx_arm_ctrl_single_node")
        log_startup(self.get_logger())

        # ros parameters
        self._declare_parameters()
        self._load_parameters()
        if collect_feedback_evidence is True and self.is_nero:
            from .publication_evidence import PublicationEvidence
            self.publication_evidence = PublicationEvidence()
        self._log_parameters()

        # AgxArmFactory
        self._init_agx_arm()

        # effector
        self._init_effector()

        # publishers
        self._setup_publishers()

        # subscribers
        self._setup_subscribers()

        # services
        self._setup_services()

        # publisher thread
        self.publisher_thread = threading.Thread(target=self._publish_thread)
        self.publisher_thread.start()

    # initialization methods
    def _declare_parameters(self):
        self.declare_parameter("can_port", "can0")
        self.declare_parameter("arm_type", "piper")
        self.declare_parameter("auto_enable", True)
        self.declare_parameter("fast_mode", False)
        self.declare_parameter("speed_percent", 0)
        self.declare_parameter("fw_version", "")
        self.declare_parameter("pub_rate", 200)
        self.declare_parameter("enable_timeout", 5.0)
        self.declare_parameter("effector_type", "none")
        self.declare_parameter("revo2_type", "left")
        self.declare_parameter("tcp_offset", [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        self.declare_parameter("gripper_default_effort", 1.0)
        self.declare_parameter("control_enabled", True)

    def _load_parameters(self):
        self.can_port = self.get_parameter("can_port").value
        self.arm_type = self.get_parameter("arm_type").value
        self.auto_enable = self.get_parameter("auto_enable").value
        self.fast_mode = self.get_parameter("fast_mode").value
        self.speed_percent = self.get_parameter("speed_percent").value
        self.fw_version = self.get_parameter("fw_version").value.strip()
        self.pub_rate = self.get_parameter("pub_rate").value
        self.enable_timeout = self.get_parameter("enable_timeout").value
        self.effector_type = self.get_parameter("effector_type").value
        self.revo2_type = self.get_parameter("revo2_type").value
        self.tcp_offset = self.get_parameter("tcp_offset").value
        self.gripper_default_effort = self.get_parameter("gripper_default_effort").value
        self.control_enabled = self.get_parameter("control_enabled").value

        if self.arm_type not in ArmModel.__dict__.values():
            self.get_logger().error(
                f"Unsupported arm_type '{self.arm_type}', "
                f"expected one of {list(ArmModel.__dict__.values())}."
            )
            exit(1)

        if self.fw_version and not re.fullmatch(r"v\d{3,4}", self.fw_version):
            self.get_logger().error(
                "fw_version must use v followed by 3 or 4 digits, " "for example v190 or v1891"
            )
            exit(1)

        self.firmware_version = None
        self.firmware_profile = None
        if self.fw_version:
            self.firmware_version = self._expand_fw_version(self.fw_version)
            self.firmware_profile = self._resolve_firmware_profile(self.firmware_version)

        if self.gripper_default_effort < 0:
            self.get_logger().warn(
                "gripper_default_effort should be greater than 0, "
                f"but got {self.gripper_default_effort}. "
                "Setting it to default value 1.0"
            )
            self.gripper_default_effort = 1.0

        # variables
        self.is_piper = "piper" in self.arm_type
        self.is_nero = "nero" in self.arm_type
        self.is_switch_seamlessly = True
        self.is_mit_mode = False
        self.enable_flag = False
        self.feedback_loss_latched = feedback_recovery_required()
        self.control_ready = False
        self.drag_teach_active = False
        self.servo_active = False
        self.servo_segment = None
        self.servo_velocity_filter = None
        self.servo_cartesian_intent = None
        self.servo_cartesian_revision = None
        self.servo_cartesian_axes = None
        self.servo_xyz_reversal = None
        self.servo_tracking_governor = None
        self.servo_neutral = False
        self.servo_hold_zero = False
        self.servo_hold_q = None
        self.servo_error = ""
        self.servo_diagnostics = {}
        self.servo_lease_at = self.servo_packet_at = self.servo_started_at = 0.0
        self._control_ready_logged = False
        self.cpv_cv_configured_joints = set()
        self.arm_joint_names = list()
        self.arm_joint_count = 0
        self._control_gate_block_logged = False

    def _log_parameters(self):
        self.get_logger().info(f"can_port: {self.can_port}")
        self.get_logger().info(f"arm_type: {self.arm_type}")
        self.get_logger().info(f"auto_enable: {self.auto_enable}")
        self.get_logger().info(f"fast_mode: {self.fast_mode}")
        if 0 < self.speed_percent <= 100:
            self.get_logger().info(f"speed_percent: {self.speed_percent}")
        if self.fw_version:
            self.get_logger().info(
                f"fw_version: {self.fw_version}, {self.firmware_version}, {self.firmware_profile}"
            )
        self.get_logger().info(f"pub_rate: {self.pub_rate}")
        self.get_logger().info(f"enable_timeout: {self.enable_timeout}")
        self.get_logger().info(f"effector_type: {self.effector_type}")
        if "revo2" in self.effector_type:
            self.get_logger().info(f"revo2_type: {self.revo2_type}")
        self.get_logger().info(f"tcp_offset: {self.tcp_offset}")
        self.get_logger().info(f"gripper_default_effort: {self.gripper_default_effort}")
        self.get_logger().info(f"control_enabled: {self.control_enabled}")

    def _init_agx_arm(self):
        config_kwargs = {
            "robot": self.arm_type,
            "comm": "can",
            "channel": self.can_port,
        }
        if self.firmware_profile is not None:
            config_kwargs["firmeware_version"] = self.firmware_profile

        config: PiperCanDefaultConfig = create_agx_arm_config(**config_kwargs)
        self.agx_arm = AgxArmFactory.create_arm(config)
        self.agx_arm.connect()

        self.arm_joint_names = list(config["joint_limits"].keys())
        self.arm_limits = dict(config["joint_limits"])
        if self.is_nero:
            import xml.etree.ElementTree as ET

            model_path = (
                Path(get_package_share_directory("agx_arm_description"))
                / "agx_arm_urdf/nero/urdf/nero_description.urdf"
            )
            position_limits = {
                j.attrib["name"]: (
                    float(j.find("limit").attrib["lower"]),
                    float(j.find("limit").attrib["upper"]),
                )
                for j in ET.parse(model_path).findall("joint")
                if j.attrib["type"] == "revolute"
            }
            self.arm_limits = intersect_position_limits(self.arm_limits, position_limits)

        model_path = (
            Path(get_package_share_directory("agx_arm_moveit")) / "config/joint_limits.yaml"
        )
        model_limits = yaml.safe_load(model_path.read_text())["joint_limits"]
        self.arm_velocity_limits = {
            name: float(model_limits[name]["max_velocity"]) for name in self.arm_limits
        }
        if any(
            not model_limits[name].get("has_velocity_limits") or not math.isfinite(v) or v <= 0
            for name, v in self.arm_velocity_limits.items()
        ):
            raise ValueError("模型关节速度上限无效")
        self.arm_joint_count = self.agx_arm.joint_nums

        if feedback_recovery_required():
            self.enable_flag = False
            self.control_enabled = False
            self.get_logger().warn("上次通信中断尚未人工核验，保持控制关闭")
        elif self.auto_enable:
            if not self._enable_arm(True, self.enable_timeout):
                self.get_logger().error("Failed to auto-enable the arm")
        else:
            time.sleep(0.1)
            self.enable_flag = self.agx_arm.get_joint_enable_status(255)

        if self.firmware_version is None:
            firmware = None
            start_time = time.time()
            while time.time() - start_time < self.enable_timeout:
                firmware = self.agx_arm.get_firmware()
                if firmware:
                    break
                time.sleep(0.005)

            if not firmware:
                self.get_logger().error("Failed to get firmware version")
                exit(1)

            self.firmware_version = firmware["software_version"]
            self.firmware_profile = self._resolve_firmware_profile(self.firmware_version)
            self.get_logger().info(
                f"fw_version: {self.firmware_profile}, {self.firmware_version}, "
                f"{self.firmware_profile}"
            )

        if self.is_piper:
            self.is_switch_seamlessly = not (
                self.firmware_profile == PiperFW.DEFAULT
                or (
                    self.firmware_profile == PiperFW.V183
                    and int(self.firmware_version.rsplit("-", 1)[1]) < 5
                )
            )

        if not self.fw_version and self.firmware_profile != PiperFW.DEFAULT:
            self.agx_arm.disconnect()
            config = create_agx_arm_config(
                robot=self.arm_type,
                comm="can",
                channel=self.can_port,
                firmeware_version=self.firmware_profile,
            )
            self.agx_arm = AgxArmFactory.create_arm(config)
            self.agx_arm.connect()

        if 0 < self.speed_percent <= 100:
            self.agx_arm.set_speed_percent(self.speed_percent)
        self.agx_arm.set_tcp_offset(self.tcp_offset)

    def _resolve_firmware_profile(self, firmware_version):
        try:
            return resolve_firmware_profile(self.arm_type, firmware_version)
        except (TypeError, ValueError) as exc:
            self.get_logger().error(str(exc))
            exit(1)

    def _expand_fw_version(self, firmware_version):
        compact_version = firmware_version[1:]
        if "piper" in self.arm_type:
            return f"S-V{compact_version[0]}.{compact_version[1]}-" f"{compact_version[2]}"
        return f"{compact_version[0]}.{compact_version[1:]}"

    def _init_effector(self):
        self.gripper: Optional[AgxGripperWrapper] = None
        self.hand: Optional[Revo2Wrapper] = None

        if self.effector_type == "agx_gripper":
            self.gripper = AgxGripperWrapper(self.agx_arm)
            if self.gripper.initialize():
                self.get_logger().info("AgxGripper initialized successfully")
            else:
                self.get_logger().error("Failed to initialize AgxGripper")
                self.gripper = None
        elif self.effector_type == "revo2" and self.is_switch_seamlessly:
            self.hand = Revo2Wrapper(self.agx_arm)
            if self.hand.initialize():
                self.get_logger().info("Revo2 hand initialized successfully")
            else:
                self.get_logger().error("Failed to initialize Revo2 hand")
                self.hand = None
        elif self.effector_type in ("revo2_pro", "revo2_touch"):
            wrapper_class = (
                Revo2ProWrapper if self.effector_type == "revo2_pro" else Revo2TouchWrapper
            )
            hand_name = "Revo2 Pro" if self.effector_type == "revo2_pro" else "Revo2 Touch"
            self.hand = wrapper_class(self.agx_arm, hand_side=self.revo2_type)
            if self.hand.initialize():
                self.get_logger().info(f"{hand_name} hand initialized successfully")
            else:
                self.get_logger().error(f"Failed to initialize {hand_name} hand")
                self.hand = None

    def _get_finger_position_max(self, finger_attr: str) -> float:
        if self.effector_type in ("revo2_pro", "revo2_touch"):
            return float(REVO2_BRIDGE_FINGER_POSITION_MAX[finger_attr])
        return REVO2_FINGER_POSITION_MAX[finger_attr]

    def _get_hand_joint_names(self):
        if self.hand is None:
            return []
        if self.hand.is_hand_left():
            return REVO2_LEFT_HAND_JOINT_NAMES
        if self.hand.is_hand_right():
            return REVO2_RIGHT_HAND_JOINT_NAMES
        if self.revo2_type == "left":
            return REVO2_LEFT_HAND_JOINT_NAMES
        return REVO2_RIGHT_HAND_JOINT_NAMES

    def _setup_publishers(self):
        self.servo_active_pub = self.create_publisher(Bool, "feedback/servo_jog_active", 1)
        self.servo_error_pub = self.create_publisher(String, "feedback/servo_jog_status", 1)
        self.servo_diag_pub = self.create_publisher(String, "feedback/servo_jog_diagnostics", 1)
        self.create_timer(
            0.2,
            lambda: self.servo_diag_pub.publish(String(data=json.dumps(self.servo_diagnostics))),
        )
        self.create_timer(0.1, lambda: self.servo_active_pub.publish(Bool(data=self.servo_active)))
        self.create_timer(0.1, lambda: self.servo_error_pub.publish(String(data=self.servo_error)))
        self.create_timer(0.02, self._servo_watchdog)
        self.create_timer(0.01, self._servo_sample)
        self.drag_teach_pub = self.create_publisher(Bool, "feedback/drag_teach_active", 10)
        self.create_timer(
            0.5, lambda: self.drag_teach_pub.publish(Bool(data=self.drag_teach_active))
        )
        self.joint_states_pub = self.create_publisher(JointState, "feedback/joint_states", 1)
        # self.flange_pose_pub = self.create_publisher(
        #     PoseStamped, "feedback/flange_pose", 1
        # )
        self.tcp_pose_pub = self.create_publisher(PoseStamped, "feedback/tcp_pose", 1)
        self.arm_status_pub = self.create_publisher(AgxArmStatus, "feedback/arm_status", 1)
        self.leader_joint_states_pub = self.create_publisher(
            JointState, "feedback/leader_joint_states", 1
        )
        if self.gripper is not None:
            self.gripper_status_pub = self.create_publisher(
                GripperStatus, "feedback/gripper_status", 1
            )
        if self.hand is not None and self.effector_type == "revo2":
            self.hand_status_pub = self.create_publisher(HandStatus, "feedback/hand_status", 1)

    def _setup_subscribers(self):
        self.create_subscription(
            JointTrajectory, "/agx_servo/trajectory", self._servo_trajectory, 1
        )
        self.create_subscription(Bool, "/agx_servo/driver_lease", self._servo_lease, 1)
        self.create_subscription(TwistStamped, "/agx_servo/delta_twist_cmds", self._servo_cartesian_command, 1)
        self.create_subscription(
            JointState, "control/joint_states", self._joint_states_callback, 1
        )
        self.create_subscription(JointState, "control/move_j", self._move_j_callback, 1)
        self.create_subscription(PoseStamped, "control/move_p", self._move_p_callback, 1)
        self.create_subscription(PoseStamped, "control/move_l", self._move_l_callback, 1)
        self.create_subscription(PoseArray, "control/move_c", self._move_c_callback, 1)
        self.create_subscription(JointState, "control/move_js", self._move_js_callback, 1)
        if hasattr(self.agx_arm, "move_cpv_pos"):
            self.create_subscription(JointState, "control/move_cpv", self._move_cpv_callback, 1)
        self.create_subscription(MoveMITMsg, "control/move_mit", self._move_mit_callback, 1)
        if self.hand is not None and self.effector_type == "revo2":
            self.create_subscription(HandCmd, "control/hand", self._hand_cmd_callback, 1)
            self.create_subscription(
                HandPositionTimeCmd,
                "control/hand_position_time",
                self._hand_position_time_cmd_callback,
                1,
            )

    def _setup_services(self):
        self.create_service(SetBool, "servo_jog_enable", self._servo_gate)
        self.create_service(SetBool, "drag_teach", self._drag_teach_callback)
        self.create_service(SetBool, "enable_agx_arm", self._enable_callback)
        self.create_service(SetBool, "control_enable", self._control_gate_callback)
        self.create_service(Empty, "move_home", self._move_home_callback)
        self.create_service(Empty, "emergency_stop", self._emergency_stop_callback)
        if not self.is_switch_seamlessly:
            self.create_service(Empty, "exit_teach_mode", self._exit_teach_mode_callback)

    # utility methods
    def _servo_gate(self, request, response):
        try:
            if request.data:
                if self.feedback_loss_latched or feedback_recovery_required():
                    raise ValueError("通信曾中断，请先人工恢复使能")
                if self.drag_teach_active or not self._check_arm_ready():
                    raise ValueError("请退出示教并等待正常关节反馈")
                if not self.agx_arm.get_joint_enable_status(255):
                    raise ValueError("请先使能机械臂")
                status = self.agx_arm.get_arm_status()
                if status is None or status.hz < 10 or status.msg.arm_status != 0:
                    raise ValueError("机械臂状态异常")
                self.agx_arm.set_speed_percent(self.speed_percent or 100)
                self.control_enabled = False
                self.servo_started_at = self.servo_lease_at = self.servo_packet_at = (
                    time.monotonic()
                )
                self.servo_error = ""
                q = self.agx_arm.get_joint_angles()
                if q is None or q.hz < 10:
                    raise ValueError("正常关节反馈不可用")
                self.servo_diagnostics = {
                    "sdk_frames": 0,
                    "start_q": list(q.msg) if q else [],
                    "started_at": time.time(),
                }
                self.servo_segment = None
                self.servo_velocity_filter = ServoVelocityFilter(len(self.arm_joint_names))
                self.servo_cartesian_intent = None
                self.servo_cartesian_revision = None
                self.servo_cartesian_axes = None
                self.servo_xyz_reversal = None
                self.servo_tracking_governor = None
                self.servo_neutral = False
                self.servo_hold_zero = False
                self.servo_hold_q = None
                self.servo_sample_at = time.monotonic()
                self.agx_arm.set_motion_mode('j')
                self.agx_arm.set_auto_set_motion_mode_enabled(False)
                self.servo_active = True
            else:
                self._halt_servo("连续点动已停止")
            response.success = True
            response.message = "连续点动入口已开启" if request.data else "连续点动入口已关闭"
        except Exception as exc:
            response.success = False
            response.message = str(exc)
        return response

    def _halt_servo(self, reason):
        from agx_studio_common.stop_trace import trace_stop
        was_active = self.servo_active
        self.servo_segment = None
        self.servo_velocity_filter = None
        self.servo_cartesian_intent = None
        self.servo_cartesian_revision = None
        self.servo_cartesian_axes = None
        self.servo_xyz_reversal = None
        self.servo_tracking_governor = None
        self.servo_neutral = False
        self.servo_hold_zero = False
        self.servo_hold_q = None
        self.servo_active = False
        self.control_enabled = False
        if was_active:
            trace_stop(self, 'driver_gate_closed',
                       session_started_at=self.servo_diagnostics.get('started_at'),
                       sdk_frames=self.servo_diagnostics.get('sdk_frames'),
                       last_sdk_target_wall_ns=self.servo_diagnostics.get(
                           'last_sdk_target_wall_ns'),
                       last_sdk_target_monotonic_ns=self.servo_diagnostics.get(
                           'last_sdk_target_monotonic_ns'))
            self.agx_arm.set_auto_set_motion_mode_enabled(True)
            self.servo_error = reason
            q = self.agx_arm.get_joint_angles()
            self.servo_diagnostics["stop_reason"] = reason
            if q is not None:
                self.servo_diagnostics["final_q"] = list(q.msg)
            if q is not None and q.hz >= 10 and self.agx_arm.is_ok():
                self.agx_arm.move_j(list(q.msg))
                trace_stop(self, 'driver_hold_submitted')
            trace_stop(self, 'driver_halt_complete')
            self.get_logger().info(reason)

    def _servo_lease(self, msg):
        if self.servo_active:
            if msg.data:
                self.servo_lease_at = time.monotonic()
            else:
                self._halt_servo("按键松开，连续点动停止")

    def _servo_cartesian_command(self, msg):
        # Observe the existing supervised input; this callback never opens a
        # gate, renews a lease or sends an SDK target.
        if not self.servo_active:
            return
        try:
            now = time.monotonic()
            if now-self.servo_lease_at > .2:
                raise ValueError('连续点动会话已失效')
            if msg.header.frame_id not in ('', 'base_link'):
                self.servo_cartesian_intent = None
                self.servo_cartesian_revision = None
                self.servo_cartesian_axes = None
                return
            stamp = msg.header.stamp.sec + msg.header.stamp.nanosec / 1e9
            if stamp != 0. and abs(self.get_clock().now().nanoseconds/1e9-stamp) > .2:
                raise ValueError('末端输入方向已过期')
            from agx_arm_ctrl.servo_operator_intent import CartesianCommandIntent
            if self.servo_cartesian_intent is None:
                self.servo_cartesian_intent = CartesianCommandIntent()
            v, w = msg.twist.linear, msg.twist.angular
            self.servo_cartesian_intent.update((v.x,v.y,v.z),(w.x,w.y,w.z),now)
        except Exception as exc:
            self._halt_servo(str(exc))

    def _servo_watchdog(self):
        if self.servo_active:
            now = time.monotonic()
            try:
                intent = getattr(self, 'servo_cartesian_intent', None)
                if intent is not None:
                    intent.snapshot(now)
                pending = getattr(self, 'servo_xyz_reversal', None)
                if pending is not None and now > pending['deadline']:
                    raise ValueError('XYZ 换向输出尚未确认，已停止')
            except ValueError as exc:
                self._halt_servo(str(exc))
                return
            if now - self.servo_lease_at > 0.2 or (
                not (getattr(self, 'servo_neutral', False) and getattr(self, 'servo_hold_zero', False))
                and now - self.servo_started_at > 0.5 and now - self.servo_packet_at > 0.2
            ):
                self._halt_servo("连续点动指令超时，已停止")

    def _servo_trajectory(self, msg):
        if not self.servo_active:
            return
        try:
            if self.drag_teach_active or time.monotonic() - self.servo_lease_at > 0.2:
                raise ValueError("连续点动会话已失效")
            if len(msg.points) != 1:
                raise ValueError("连续点动只接受单帧 Servo 轨迹")
            stamp = msg.header.stamp.sec + msg.header.stamp.nanosec / 1e9
            # Humble Servo intentionally stamps outgoing trajectories with
            # zero: execute immediately. Freshness is enforced by the short
            # output horizon, queue depth 1, and independent driver lease.
            if stamp != 0.0 and abs(self.get_clock().now().nanoseconds / 1e9 - stamp) > 0.2:
                raise ValueError("Servo 轨迹时间已过期")
            horizon = (
                msg.points[0].time_from_start.sec + msg.points[0].time_from_start.nanosec / 1e9
            )
            if not 0.0 < horizon <= 0.1:
                raise ValueError("Servo 单帧时间跨度无效")
            q = self.agx_arm.get_joint_angles()
            status = self.agx_arm.get_arm_status()
            if (
                q is None
                or q.hz < 10
                or status is None
                or status.hz < 10
                or status.msg.arm_status != 0
            ):
                raise ValueError("正常关节反馈不可用")
            point = msg.points[0]
            actual = dict(zip(self.arm_joint_names, q.msg))
            was_neutral = getattr(self, 'servo_neutral', False)
            previous_q = ((getattr(self, 'servo_hold_q', None) or list(q.msg)) if was_neutral
                          else self.servo_diagnostics.get("last_segment_target_q"))
            previous = (
                dict(zip(self.arm_joint_names, previous_q)) if previous_q is not None else None
            )
            elapsed = (min(horizon, .05) if was_neutral else
                       time.monotonic() - self.servo_packet_at if previous is not None else None)
            names, velocities = list(msg.joint_names), list(point.velocities)
            validate_servo_stream_setpoint(
                names, list(point.positions), velocities, actual, self.arm_limits,
                horizon, previous, elapsed, velocity_limits=self.arm_velocity_limits,
                feedback_leash=CONTINUOUS_FEEDBACK_LEASH_RAD,
            )
            # Validate raw inputs above before updating filter state. Keep state
            # in canonical joint order even if Servo changes message ordering.
            raw_by_name = dict(zip(names, velocities))
            dt = min(horizon, .05) if elapsed is None else elapsed
            intent = getattr(self, 'servo_cartesian_intent', None)
            cartesian = intent.snapshot(time.monotonic()) if intent is not None else None
            previous_revision = getattr(self, 'servo_cartesian_revision', None)
            previous_axes = getattr(self, 'servo_cartesian_axes', None)
            operator_neutral = cartesian is not None and not any(cartesian[0])
            operator_change = (cartesian is not None and previous_revision is not None
                               and cartesian[1] != previous_revision)
            if cartesian is not None:
                self.servo_cartesian_revision = cartesian[1]
                self.servo_cartesian_axes = cartesian[0]
            else:
                self.servo_cartesian_revision = None
                self.servo_cartesian_axes = None
            self.servo_diagnostics['xyz_intent_revision'] = cartesian[1] if cartesian else None
            if cartesian is None or operator_neutral:
                self.servo_xyz_reversal = None
            elif operator_change and intent.is_reversal(previous_axes):
                reference = list(self.servo_velocity_filter.second)
                if math.sqrt(sum(v*v for v in reference)) > 1e-4:
                    self.servo_xyz_reversal = dict(revision=cartesian[1],reference=reference,
                                                   deadline=time.monotonic()+.15)
            pending = getattr(self, 'servo_xyz_reversal', None)
            operator_waiting = False
            if pending is not None:
                if pending['revision'] != cartesian[1]:
                    self.servo_xyz_reversal = None
                else:
                    if time.monotonic() > pending['deadline']:
                        raise ValueError('XYZ 换向输出尚未确认，已停止')
                    reference = pending['reference']
                    canonical = [raw_by_name[n] for n in self.arm_joint_names]
                    product = math.sqrt(sum(v*v for v in reference)*sum(v*v for v in canonical))
                    if product > 0 and sum(a*b for a,b in zip(reference,canonical)) < -.5*product:
                        self.servo_xyz_reversal = None
                    else:
                        operator_waiting = True
            reversals_before = self.servo_velocity_filter.reversals
            raw_velocity = [raw_by_name[n] for n in self.arm_joint_names]
            if cartesian is not None:
                # Servo's velocity is a filtered position-tracking correction,
                # not the operator's direction. Do not brake on its short
                # opposite corrections during an unchanged XYZ command.
                filtered = self.servo_velocity_filter.update(raw_velocity, dt, detect_reversal=False)
            else:
                filtered = self.servo_velocity_filter.update(raw_velocity, dt)
            reversal_brake = not was_neutral and self.servo_velocity_filter.reversals != reversals_before
            if not any(velocities) or reversal_brake or operator_neutral or operator_change or operator_waiting:
                # A zero Servo frame cancels the old moving target. The
                # sampling timer latches measured position for a stationary
                # hold; it never continues chasing the old integration lead.
                self.servo_velocity_filter.update([0.]*len(self.arm_joint_names), dt)
                if not was_neutral:
                    self.servo_hold_q = None
                    self.servo_sample_at = time.monotonic()
                self.servo_neutral = True
                self.servo_hold_zero = operator_neutral or (not any(velocities) and not operator_waiting)
                self.servo_segment = None
                self.servo_tracking_governor = None
                self.servo_diagnostics.update(neutral_hold=True,
                    hold_reason=('operator_neutral' if operator_neutral else
                                 'operator_direction_change' if operator_change or operator_waiting else
                                 'direction_reversal' if reversal_brake else 'neutral'),
                    velocity_filter_reversals=self.servo_velocity_filter.reversals,
                    raw_velocity=[raw_by_name[n] for n in self.arm_joint_names],
                    filtered_velocity=[0.]*len(self.arm_joint_names),
                    governed_velocity=[0.]*len(self.arm_joint_names))
                self.servo_packet_at = time.monotonic()
                return
            self.servo_diagnostics['raw_velocity'] = [raw_by_name[n] for n in self.arm_joint_names]
            self.servo_diagnostics['filtered_velocity'] = filtered
            self.servo_diagnostics['velocity_filter_tau_ms'] = round(self.servo_velocity_filter.tau * 1000)
            start = dict(zip(self.arm_joint_names, self.servo_diagnostics['start_q']))
            from agx_arm_ctrl.servo_tracking import ServoTrackingGovernor
            if getattr(self, 'servo_tracking_governor', None) is None:
                self.servo_tracking_governor = ServoTrackingGovernor(
                    len(self.arm_joint_names), CONTINUOUS_FEEDBACK_LEASH_RAD)
            reference = previous if previous is not None else start
            governed = self.servo_tracking_governor.update(
                filtered, [reference[n] for n in self.arm_joint_names],
                [actual[n] for n in self.arm_joint_names], time.monotonic(), dt)
            governed_by_name = dict(zip(self.arm_joint_names, governed))
            velocities = [governed_by_name[n] for n in names]
            self.servo_diagnostics.update(
                governed_velocity=governed,
                tracking_speed_scale=self.servo_tracking_governor.scale,
                tracking_lead_rad=self.servo_tracking_governor.lead,
                tracking_soft_lead_rad=self.servo_tracking_governor.max_lead)
            from agx_arm_ctrl.servo_position_envelope import limit_approach_velocity
            velocities, limit_scale = limit_approach_velocity(
                names, velocities, previous if previous is not None else start,
                actual, self.arm_limits, min(horizon, .05) if previous is None else elapsed)
            self.servo_diagnostics.update(
                limit_approach_scale=limit_scale, limit_approach_velocity=list(velocities))
            integrated = anchored_servo_stream_target(
                names, velocities, start, previous, elapsed, horizon,
            )
            target = validate_servo_stream_setpoint(
                names, integrated, velocities, actual, self.arm_limits,
                horizon, previous, elapsed, velocity_limits=self.arm_velocity_limits,
                feedback_leash=CONTINUOUS_FEEDBACK_LEASH_RAD,
            )
            if any(abs(a - b) > 1e-9 for a, b in zip(target, integrated)):
                self.servo_diagnostics["bounded_frames"] = (
                    self.servo_diagnostics.get("bounded_frames", 0) + 1
                )
            self.servo_diagnostics["peak_servo_velocity_rad_s"] = max(
                self.servo_diagnostics.get("peak_servo_velocity_rad_s", 0.0),
                max((abs(v) for v in point.velocities), default=0.0),
            )
            now = time.monotonic()
            if self.servo_segment is None:
                self.servo_segment = RollingSegment([reference[n] for n in self.arm_joint_names], now)
                self.servo_sample_at = now
            self.servo_segment.replace(
                target, now, list(q.msg),
                [self.arm_limits[n] for n in self.arm_joint_names],
                [self.arm_velocity_limits[n] for n in self.arm_joint_names],
                feedback_leash=CONTINUOUS_FEEDBACK_LEASH_RAD)
            self.servo_diagnostics['last_segment_target_q'] = list(target)
            self.servo_neutral = False
            self.servo_hold_zero = False
            self.servo_hold_q = None
            self.servo_diagnostics['neutral_hold'] = False
            self.servo_diagnostics['velocity_filter_reversals'] = self.servo_velocity_filter.reversals
            self.servo_diagnostics['segment_frames'] = self.servo_diagnostics.get('segment_frames', 0)+1
            self.servo_diagnostics['segment_duration_ms'] = round(self.servo_segment.duration*1000)
            self.servo_diagnostics['command_mode'] = 'J rolling C2 filtered 100Hz'
            self.servo_packet_at = now
        except Exception as exc:
            self._halt_servo(str(exc))

    def _servo_sample(self):
        # Only this timer writes jog samples. Lease loss discards the segment;
        # no pending trajectory can reopen the gate or resume after release.
        if not self.servo_active or (self.servo_segment is None and not getattr(self, 'servo_neutral', False)):
            return
        try:
            now = time.monotonic()
            intent = getattr(self, 'servo_cartesian_intent', None)
            if intent is not None:
                intent.snapshot(now)
            pending = getattr(self, 'servo_xyz_reversal', None)
            if pending is not None and now > pending['deadline']:
                raise ValueError('XYZ 换向输出尚未确认，已停止')
            if (self.drag_teach_active or now-self.servo_lease_at > .2
                    or not (getattr(self, 'servo_neutral', False) and getattr(self, 'servo_hold_zero', False))
                    and now-self.servo_packet_at > .2):
                raise ValueError('连续点动指令超时，已停止')
            elapsed = now-self.servo_sample_at
            if not 0 < elapsed <= .05:
                self.servo_diagnostics['rejected_sample_gap_ms'] = round(elapsed*1000, 3)
                raise ValueError(f'连续轨迹输出周期异常（{elapsed*1000:.1f} ms，最大 50 ms），已停止')
            q = self.agx_arm.get_joint_angles()
            status = self.agx_arm.get_arm_status()
            if (q is None or q.hz < 10 or status is None or status.hz < 10
                    or status.msg.arm_status != 0):
                raise ValueError('正常关节反馈不可用')
            actual = dict(zip(self.arm_joint_names, q.msg))
            if getattr(self, 'servo_neutral', False):
                from agx_arm_ctrl.servo_guard import validate_servo_setpoint
                if self.servo_hold_q is None:
                    self.servo_hold_q = list(q.msg)
                velocity = acceleration = [0.]*len(self.arm_joint_names)
                checked = validate_servo_setpoint(
                    self.arm_joint_names, self.servo_hold_q, velocity, actual,
                    self.arm_limits, max(self.arm_velocity_limits.values()),
                    CONTINUOUS_FEEDBACK_LEASH_RAD)
                self.servo_diagnostics['last_segment_target_q'] = list(checked)
                self.servo_diagnostics['neutral_sdk_frames'] = self.servo_diagnostics.get('neutral_sdk_frames', 0)+1
            else:
                target, velocity, acceleration = self.servo_segment.state(now)
                last = self.servo_diagnostics.get('last_command_q', self.servo_diagnostics['start_q'])
                checked = validate_servo_stream_setpoint(
                    self.arm_joint_names, target, velocity, actual, self.arm_limits,
                    .01, dict(zip(self.arm_joint_names,last)), elapsed,
                    velocity_limits=self.arm_velocity_limits,
                    feedback_leash=CONTINUOUS_FEEDBACK_LEASH_RAD)
                if any(abs(a-b)>1e-9 for a,b in zip(target,checked)):
                    raise ValueError('连续轨迹采样超过单帧保护，已停止')
            self.agx_arm.move_j(checked)
            from agx_studio_common.stop_trace import stamp_target
            stamp_target(self.servo_diagnostics, node=self)
            self.servo_diagnostics['sdk_frames'] = self.servo_diagnostics.get('sdk_frames',0)+1
            self.servo_diagnostics['last_command_q'] = list(checked)
            self.servo_diagnostics['last_feedback_q'] = list(q.msg)
            self.servo_diagnostics['sample_velocity'] = velocity
            self.servo_diagnostics['sample_acceleration'] = acceleration
            self.servo_diagnostics['max_sample_gap_ms'] = max(
                self.servo_diagnostics.get('max_sample_gap_ms',0),round(elapsed*1000,2))
            self.servo_sample_at = now
        except Exception as exc:
            self._halt_servo(str(exc))

    def _drag_teach_callback(self, request, response):
        try:
            if self.servo_active:
                raise ValueError("请先松开连续点动按钮")
            if not self.is_nero or not self.agx_arm.is_ok():
                raise ValueError("Nero 驱动未连接")
            joints = self.agx_arm.get_joint_angles()
            if joints is None or joints.hz < 10:
                if request.data:
                    raise ValueError("正常关节反馈未就绪，禁止进入示教")
                check_leader_still(self.agx_arm, self.arm_joint_count)
            else:
                for index in range(1, self.arm_joint_count + 1):
                    motor = self.agx_arm.get_motor_states(index)
                    if motor is None or abs(motor.msg.velocity) > 0.05:
                        raise ValueError("请停稳机械臂后切换示教／控制模式")
            status = self.agx_arm.get_arm_status()
            if (
                status is None
                or status.hz < 10
                or status.msg.arm_status != 0
                or status.msg.motion_status != 0
            ):
                raise ValueError("机械臂状态异常")
            self.control_enabled = False
            if request.data:
                self.agx_arm.set_leader_mode()
            else:
                # This is a standalone arm, not a linked follower. Normal mode
                # restores active feedback; follower mode explicitly disables it.
                self.agx_arm.set_normal_mode()
                self.agx_arm.set_motion_mode("j")
                mode_deadline = time.monotonic() + 1.5
                mode_confirmed = False
                while time.monotonic() < mode_deadline:
                    mode_status = self.agx_arm.get_arm_status()
                    normal = self.agx_arm.get_joint_angles()
                    if (
                        mode_status is not None
                        and mode_status.hz >= 10
                        and mode_status.msg.ctrl_mode == 1
                        and mode_status.msg.arm_status == 0
                        and normal is not None
                        and normal.hz >= 10
                        and 0 <= time.time() - normal.timestamp <= 0.5
                    ):
                        mode_confirmed = True
                        break
                    time.sleep(0.03)
                if not mode_confirmed:
                    raise ValueError("已请求普通控制模式，但正常关节反馈未恢复；控制门仍关闭")
            self.drag_teach_active = bool(request.data)
            self.drag_teach_pub.publish(Bool(data=self.drag_teach_active))
            response.success = True
            response.message = (
                "已发送进入拖动示教命令"
                if request.data
                else "已发送退出示教命令，等待正常反馈恢复"
            )
        except Exception as exc:
            response.success = False
            response.message = str(exc)
        return response

    def _float_to_ros_time(self, timestamp: float) -> Time:
        """Convert float timestamp to ROS Time message."""
        ros_time = Time()
        ros_time.sec = int(timestamp)
        ros_time.nanosec = int((timestamp - ros_time.sec) * 1e9)
        return ros_time

    def _safe_get_value(self, array, index, default=0.0) -> float:
        if index >= len(array):
            return default
        value = array[index]
        return default if math.isnan(value) else value

    def _check_arm_ready(self) -> bool:
        joint_states = self.agx_arm.get_joint_angles()
        if joint_states is None or joint_states.hz <= 0:
            return False
        return True

    def _check_can_control(self) -> bool:
        if self.drag_teach_active or self.servo_active:
            return False
        if not self.control_ready:
            # Startup warm-up: ignore incoming control commands until a valid
            # joint state stream is available.
            return False
        if not self._check_arm_ready():
            self.get_logger().warn("Agx_arm is not connected, cannot control")
            return False
        if not self.enable_flag:
            self.get_logger().warn("Agx_arm is not enabled, cannot control")
            return False
        if not self.control_enabled:
            if not self._control_gate_block_logged:
                self.get_logger().info("External control gate is closed, ignore control commands")
                self._control_gate_block_logged = True
            return False
        self._control_gate_block_logged = False
        return True

    def _create_pose_cmd(self, pose: Pose) -> list:
        quaternion = [
            pose.orientation.x,
            pose.orientation.y,
            pose.orientation.z,
            pose.orientation.w,
        ]
        pose_xyz = [
            pose.position.x,
            pose.position.y,
            pose.position.z,
        ]
        euler_angles = R.from_quat(quaternion).as_euler("xyz", degrees=False)
        tcp_pose = pose_xyz + euler_angles.tolist()
        flange_pose = self.agx_arm.get_tcp2flange_pose(tcp_pose)
        return flange_pose

    def _wait_motion_done(self, timeout: float = 5.0, poll_interval: float = 0.1) -> bool:
        start_time = time.time()

        while True:
            status = self.agx_arm.get_arm_status()
            if (
                status is not None
                and status.msg.motion_status
                == self.agx_arm.ARM_STATUS.MotionStatus.REACH_TARGET_POS_SUCCESSFULLY
            ):
                return True

            if time.time() - start_time > timeout:
                self.get_logger().error(
                    f"Timeout waiting for arm to motion done after {timeout} seconds"
                )
                return False
            time.sleep(poll_interval)

    def _enable_arm(self, enable: bool = True, timeout: float = 5.0) -> bool:
        action_name = "enable" if enable else "disable"

        if enable:
            wait_start = time.time()
            while time.time() - wait_start < timeout * 6:
                state = self.agx_arm.get_driver_states(1)
                if state is not None and getattr(state, "hz", 0) > 0:
                    break
                time.sleep(0.2)
            else:
                self.get_logger().warn("Timed out waiting for low-speed feedback before enabling")
        start_time = time.time()

        while not (self.agx_arm.enable() if enable else self.agx_arm.disable()):
            if time.time() - start_time > timeout:
                self.get_logger().error(
                    f"Timeout waiting for arm to {action_name} after {timeout} seconds"
                )
                return False
            time.sleep(1)

        joints_status = self.agx_arm.get_joint_enable_status(255)
        all_joints_in_target_status = joints_status if enable else not joints_status

        if all_joints_in_target_status:
            self.enable_flag = True if enable else False
            self.get_logger().info(f"All joints {action_name} status is {self.enable_flag}")
        else:
            self.get_logger().warn(
                f"Not all joints are {action_name}d after {action_name}ing the arm"
            )

        return True

    # publisher thread
    def _publish_thread(self):
        rate = self.create_rate(self.pub_rate)
        feedback_alive = False

        # publishing loop
        while rclpy.ok():
            if self.agx_arm.is_ok():
                if not feedback_alive:
                    feedback_alive = True
                    self.get_logger().info("Agx_arm feedback recovered, restoring state")
                    # A returning cable must never cause motor enable or resume.
                    self.get_logger().info("Feedback available; no automatic re-enable")
                    self._control_gate_block_logged = False
                if not self.control_ready:
                    self.control_ready = True
                    if not self._control_ready_logged:
                        self.get_logger().info("Agx_arm feedback is ready, control is now enabled")
                        self._control_ready_logged = True
                if self.publication_evidence is not None:
                    self.publication_evidence.begin()
                self._publish_joint_states()
                self._publish_pose()
                self._publish_arm_status()
                self._publish_effector_status()
                self._publish_leader_joint_states()
                if self.publication_evidence is not None:
                    self.publication_evidence.finish()
            else:
                if feedback_alive:
                    if self.publication_evidence is not None:
                        self.publication_evidence.retire()
                    feedback_alive = False
                    self.get_logger().warn("Agx_arm feedback lost")
                    self.feedback_loss_latched = True
                    self.enable_flag = False
                    self.control_enabled = False
                    self.servo_active = False
                    self.servo_segment = None
                    self.servo_lease_at = 0.
                    try:
                        record_feedback_loss(True)
                    except Exception as exc:
                        self.get_logger().error("Cannot persist feedback-loss latch: "+str(exc))
                    self.cpv_cv_configured_joints.clear()
                    self.control_ready = False
            rate.sleep()

    # publish methods
    def _get_gripper_joint_data(self):
        if self.gripper is None or not self.gripper.is_ok():
            return []
        status = self.gripper.get_status()
        if status is None:
            return []

        return [(GRIPPER_JOINT_NAME, status.width, 0.0, status.force)]

    def _get_gripper_joint_ctrl_data(self):
        if self.gripper is None:
            return []
        ctrl_states = self.gripper.get_ctrl_states()
        if ctrl_states is None:
            return []

        return [(GRIPPER_JOINT_NAME, ctrl_states.width, 0.0, ctrl_states.force)]

    def _get_hand_joint_data(self):
        if self.hand is None or not self.hand.is_ok():
            return []
        finger_pos = self.hand.get_finger_position()
        if finger_pos is None:
            return []
        joint_names = self._get_hand_joint_names()

        result = []
        for joint_name in joint_names:
            attr = REVO2_HAND_JOINT_TO_FINGER_ATTR[joint_name][0]
            max_angle = REVO2_HAND_JOINT_TO_FINGER_ATTR[joint_name][1]
            finger_max = self._get_finger_position_max(attr)
            joint_value = max(
                0.0,
                min(max_angle, getattr(finger_pos, attr, 0) * max_angle / finger_max),
            )
            result.append((joint_name, joint_value, 0.0, 0.0))

        return result

    def _publish_joint_states(self):
        joint_states = self.agx_arm.get_joint_angles()
        if joint_states is None or joint_states.hz <= 0:
            return

        velocitys = []
        efforts = []
        for joint_index in range(1, self.arm_joint_count + 1):
            ms = self.agx_arm.get_motor_states(joint_index)
            if ms is None:
                return
            velocitys.append(ms.msg.velocity)
            efforts.append(ms.msg.torque)
            if self.publication_evidence is not None:
                self.publication_evidence.observe(joint_index, ms)

        msg = JointState()
        msg.header.stamp = self._float_to_ros_time(joint_states.timestamp)

        joints_data = []
        # arm
        joints_data.extend(
            (joint_name, joint_state, velocity, effort)
            for joint_name, joint_state, velocity, effort in zip(
                self.arm_joint_names, joint_states.msg, velocitys, efforts
            )
        )
        # gripper
        joints_data.extend(self._get_gripper_joint_data())
        # hand
        joints_data.extend(self._get_hand_joint_data())
        if joints_data:
            msg.name, msg.position, msg.velocity, msg.effort = map(list, zip(*joints_data))
            if self.publication_evidence is not None:
                self.publication_evidence.observe("joints", joint_states, msg)
            self.joint_states_pub.publish(msg)

    def _publish_pose(self):
        flange_pose = self.agx_arm.get_flange_pose()
        if flange_pose is None or flange_pose.hz <= 0:
            return

        tcp_pose = self.agx_arm.get_flange2tcp_pose(flange_pose.msg)

        # pose1 = Pose()
        # pose1.position.x, pose1.position.y, pose1.position.z = flange_pose.msg[0:3]
        # roll, pitch, yaw = flange_pose.msg[3:6]
        # quaternion = R.from_euler("xyz", [roll, pitch, yaw]).as_quat()
        # The first pose uses the previously computed quaternion.

        pose2 = Pose()
        pose2.position.x, pose2.position.y, pose2.position.z = tcp_pose[0:3]
        roll, pitch, yaw = tcp_pose[3:6]
        quaternion = R.from_euler("xyz", [roll, pitch, yaw]).as_quat()
        pose2.orientation.x, pose2.orientation.y, pose2.orientation.z, pose2.orientation.w = (
            quaternion
        )

        msg = PoseStamped()
        msg.header.stamp = self._float_to_ros_time(flange_pose.timestamp)
        # msg.pose = pose1
        # self.flange_pose_pub.publish(msg)
        msg.pose = pose2
        if self.publication_evidence is not None:
            self.publication_evidence.observe("flange", flange_pose, msg)
        self.tcp_pose_pub.publish(msg)

    def _publish_arm_status(self):
        arm_status = self.agx_arm.get_arm_status()
        if arm_status is None:
            return

        msg = AgxArmStatus()
        msg.ctrl_mode = arm_status.msg.ctrl_mode
        msg.arm_status = arm_status.msg.arm_status
        msg.mode_feedback = arm_status.msg.mode_feedback
        msg.teach_status = arm_status.msg.teach_status
        msg.motion_status = arm_status.msg.motion_status
        msg.trajectory_num = arm_status.msg.trajectory_num
        err = arm_status.msg.err_status
        for i in range(self.arm_joint_count):
            angle_limit = getattr(err, f"joint_{i+1}_angle_limit")
            comm_status = getattr(err, f"communication_status_joint_{i+1}")

            msg.joint_angle_limit.append(angle_limit)
            msg.communication_status_joint.append(comm_status)

        if self.publication_evidence is not None:
            self.publication_evidence.observe("status", arm_status, msg)
        self.arm_status_pub.publish(msg)

    def _publish_leader_joint_states(self):
        leader_joint_angles = self.agx_arm.get_leader_joint_angles()
        if leader_joint_angles is None:
            return

        msg = JointState()
        msg.header.stamp = self._float_to_ros_time(leader_joint_angles.timestamp)
        names = list(self.arm_joint_names)
        positions = list(leader_joint_angles.msg)
        velocity = [0.0] * self.arm_joint_count
        effort = [0.0] * self.arm_joint_count

        for name, pos, vel, eff in self._get_gripper_joint_ctrl_data():
            names.append(name)
            positions.append(pos)
            velocity.append(vel)
            effort.append(eff)

        msg.name = names
        msg.position = positions
        msg.velocity = velocity
        msg.effort = effort
        self.leader_joint_states_pub.publish(msg)

    def _publish_gripper_status(self):
        status = self.gripper.get_status()
        if status is not None:
            msg = GripperStatus()
            msg.header.stamp = self._float_to_ros_time(status.timestamp)
            msg.width = status.width
            msg.force = status.force
            msg.voltage_too_low = status.voltage_too_low
            msg.motor_overheating = status.motor_overheating
            msg.driver_overcurrent = status.driver_overcurrent
            msg.driver_overheating = status.driver_overheating
            msg.sensor_status = status.sensor_status
            msg.driver_error_status = status.driver_error_status
            msg.driver_enable_status = status.driver_enable_status
            msg.homing_status = status.homing_status
            if self.publication_evidence is not None:
                self.publication_evidence.observe("gripper", status, msg)
            self.gripper_status_pub.publish(msg)

    def _publish_hand_status(self):
        hand_status = self.hand.get_status()
        finger_pos = self.hand.get_finger_position()
        if hand_status is not None:
            msg = HandStatus()
            msg.header.stamp = self._float_to_ros_time(hand_status.timestamp)
            msg.left_or_right = hand_status.left_or_right
            # status
            msg.thumb_tip_status = hand_status.thumb_tip
            msg.thumb_base_status = hand_status.thumb_base
            msg.index_finger_status = hand_status.index_finger
            msg.middle_finger_status = hand_status.middle_finger
            msg.ring_finger_status = hand_status.ring_finger
            msg.pinky_finger_status = hand_status.pinky_finger
            # position
            if finger_pos is not None:
                msg.thumb_tip_pos = finger_pos.thumb_tip
                msg.thumb_base_pos = finger_pos.thumb_base
                msg.index_finger_pos = finger_pos.index_finger
                msg.middle_finger_pos = finger_pos.middle_finger
                msg.ring_finger_pos = finger_pos.ring_finger
                msg.pinky_finger_pos = finger_pos.pinky_finger
            self.hand_status_pub.publish(msg)

    def _publish_effector_status(self):
        if self.gripper is not None and self.gripper.is_ok():
            self._publish_gripper_status()
        if self.hand is not None and self.hand.is_ok() and self.effector_type == "revo2":
            self._publish_hand_status()

    # arm control callbacks
    def _control_arm_joints(self, joint_pos):
        arm_joints = {
            name: value for name, value in joint_pos.items() if name in self.arm_joint_names
        }
        if arm_joints:
            joints = [arm_joints.get(name, 0) for name in self.arm_joint_names]
            if self.fast_mode:
                self.agx_arm.move_js(joints)
                self.is_mit_mode = True
            else:
                self.agx_arm.move_j(joints)
                self.is_mit_mode = False

    def _control_gripper_joint(self, joint_pos, joint_effort):
        if self.gripper is None:
            return

        if GRIPPER_JOINT_NAME not in joint_pos:
            return

        width = abs(joint_pos[GRIPPER_JOINT_NAME])
        force = (
            joint_effort.get(GRIPPER_JOINT_NAME, self.gripper_default_effort)
            or self.gripper_default_effort
        )

        try:
            self.gripper.move(width=width, force=force)
        except ValueError as e:
            self.get_logger().warn(str(e))

    def _control_hand_joints(self, joint_pos):
        hand_joints = {}
        for name, value in joint_pos.items():
            if name not in REVO2_HAND_JOINT_NAMES:
                continue
            attr, max_angle = REVO2_HAND_JOINT_TO_FINGER_ATTR[name]
            finger_max = self._get_finger_position_max(attr)
            hand_joints[name] = max(0, int(value / max_angle * finger_max))
        if not hand_joints:
            return

        if self.hand is None:
            self.get_logger().warn("revo2 hand not initialized")
            return
        finger_kwargs = {
            REVO2_HAND_JOINT_TO_FINGER_ATTR[name][0]: value
            for name, value in hand_joints.items()
            if name in REVO2_HAND_JOINT_TO_FINGER_ATTR
        }
        if finger_kwargs:
            try:
                self.hand.position_ctrl(**finger_kwargs)
            except ValueError as e:
                self.get_logger().warn(str(e))

    def _joint_states_callback(self, msg: JointState):
        if not self._check_can_control():
            return

        joint_pos = {
            name: self._safe_get_value(msg.position, idx) for idx, name in enumerate(msg.name)
        }
        joint_effort = {
            name: self._safe_get_value(msg.effort, idx) for idx, name in enumerate(msg.name)
        }
        self._control_arm_joints(joint_pos)
        self._control_gripper_joint(joint_pos, joint_effort)
        self._control_hand_joints(joint_pos)

    def _move_j_callback(self, msg: JointState):
        if not self._check_can_control():
            return

        joint_pos = {}
        joint_effort = {}
        for idx, joint_name in enumerate(msg.name):
            joint_pos[joint_name] = self._safe_get_value(msg.position, idx)
            joint_effort[joint_name] = self._safe_get_value(msg.effort, idx)

        arm_joints = {
            name: value for name, value in joint_pos.items() if name in self.arm_joint_names
        }
        if arm_joints:
            joints = [arm_joints.get(name, 0) for name in self.arm_joint_names]
            self.agx_arm.move_j(joints)
            self.is_mit_mode = False
        self._control_gripper_joint(joint_pos, joint_effort)
        self._control_hand_joints(joint_pos)

    def _move_p_callback(self, msg: PoseStamped):
        if not self._check_can_control():
            return

        pose_cmd = self._create_pose_cmd(msg.pose)
        self.agx_arm.move_p(pose_cmd)
        self.is_mit_mode = False

    def _move_l_callback(self, msg: PoseStamped):
        if not self._check_can_control():
            return

        pose_cmd = self._create_pose_cmd(msg.pose)
        self.agx_arm.move_l(pose_cmd)
        self.is_mit_mode = False

    def _move_c_callback(self, msg: PoseArray):
        if not self._check_can_control():
            return
        if len(msg.poses) < 3:
            self.get_logger().error(f"move_c requires at least 3 poses, but got {len(msg.poses)}")
            return

        pose_start = self._create_pose_cmd(msg.poses[0])
        pose_mid = self._create_pose_cmd(msg.poses[1])
        pose_end = self._create_pose_cmd(msg.poses[2])
        self.agx_arm.move_c(pose_start, pose_mid, pose_end)
        self.is_mit_mode = False

    def _move_js_callback(self, msg: JointState):
        if not self._check_can_control():
            return

        joint_pos = {}
        joint_effort = {}
        for idx, joint_name in enumerate(msg.name):
            joint_pos[joint_name] = self._safe_get_value(msg.position, idx)
            joint_effort[joint_name] = self._safe_get_value(msg.effort, idx)

        arm_joints = {
            name: value for name, value in joint_pos.items() if name in self.arm_joint_names
        }
        if arm_joints:
            joints = [arm_joints.get(name, 0) for name in self.arm_joint_names]
            self.agx_arm.move_js(joints)
            self.is_mit_mode = True
        self._control_gripper_joint(joint_pos, joint_effort)
        self._control_hand_joints(joint_pos)

    def _ensure_cpv_joint_velocity(self, joint_index: int) -> bool:
        """Configure CPV contour velocity for a single joint when unset."""
        if joint_index in self.cpv_cv_configured_joints:
            return True

        try:
            contour_velocity = self.agx_arm.get_cpv_cv(joint_index)
            if contour_velocity:
                self.cpv_cv_configured_joints.add(joint_index)
                return True
            limits = self.agx_arm.get_joint_angle_vel_limits(joint_index)
            max_speed = None
            if limits is not None and limits.msg is not None:
                max_speed = limits.msg.max_joint_spd
            if max_speed:
                if not self.agx_arm.set_cpv_cv(joint_index, max_speed):
                    self.get_logger().warn(
                        f"Failed to set CPV contour velocity for joint " f"{joint_index}"
                    )
        except Exception as e:
            self.get_logger().error(
                f"Failed to configure CPV contour velocity for joint " f"{joint_index}: {e}"
            )
        self.cpv_cv_configured_joints.add(joint_index)
        return True

    def _move_cpv_callback(self, msg: JointState):
        if not self._check_can_control():
            return

        joint_pos = {}
        joint_effort = {}
        for idx, joint_name in enumerate(msg.name):
            joint_pos[joint_name] = self._safe_get_value(msg.position, idx)
            joint_effort[joint_name] = self._safe_get_value(msg.effort, idx)

        arm_joints = {
            name: value for name, value in joint_pos.items() if name in self.arm_joint_names
        }
        for joint_index, name in enumerate(self.arm_joint_names, start=1):
            if name not in arm_joints:
                continue
            if not self._ensure_cpv_joint_velocity(joint_index):
                return
            self.agx_arm.move_cpv_pos(joint_index, arm_joints[name])
        if arm_joints:
            self.is_mit_mode = False
        self._control_gripper_joint(joint_pos, joint_effort)
        self._control_hand_joints(joint_pos)

    def _move_mit_callback(self, msg: MoveMITMsg):
        if not self._check_can_control():
            return

        arrays = [msg.joint_index, msg.p_des, msg.v_des, msg.kp, msg.kd, msg.torque]
        if len(set(len(arr) for arr in arrays)) > 1:
            self.get_logger().error("MoveMITMsg arrays have inconsistent lengths")
            return

        if not arrays[0]:
            self.get_logger().warn("Received empty MoveMITMsg")
            return

        for i in range(len(msg.joint_index)):
            params = {
                "joint_index": msg.joint_index[i],
                "p_des": msg.p_des[i],
                "v_des": msg.v_des[i],
                "kp": msg.kp[i],
                "kd": msg.kd[i],
                "t_ff": msg.torque[i],
            }

            self.agx_arm.move_mit(**params)
        self.is_mit_mode = True

    # effector control callbacks
    def _hand_position_time_cmd_callback(self, msg: HandPositionTimeCmd):
        if self.hand is None:
            self.get_logger().warn("revo2 hand not initialized")
            return

        try:
            self.hand.position_time_ctrl(
                mode="pos",
                thumb_tip=msg.thumb_tip_pos,
                thumb_base=msg.thumb_base_pos,
                index_finger=msg.index_finger_pos,
                middle_finger=msg.middle_finger_pos,
                ring_finger=msg.ring_finger_pos,
                pinky_finger=msg.pinky_finger_pos,
            )
            self.hand.position_time_ctrl(
                mode="time",
                thumb_tip=msg.thumb_tip_time,
                thumb_base=msg.thumb_base_time,
                index_finger=msg.index_finger_time,
                middle_finger=msg.middle_finger_time,
                ring_finger=msg.ring_finger_time,
                pinky_finger=msg.pinky_finger_time,
            )
        except ValueError as e:
            self.get_logger().error(f"hand control param error: {e}")

    def _hand_cmd_callback(self, msg: HandCmd):
        if self.hand is None:
            self.get_logger().warn("revo2 hand not initialized")
            return

        mode_to_method = {
            "position": self.hand.position_ctrl,
            "speed": self.hand.speed_ctrl,
            "current": self.hand.current_ctrl,
        }

        mode = msg.mode.lower()
        if mode not in mode_to_method:
            self.get_logger().warn(f"unknown hand control mode: {mode}")
            return

        try:
            mode_to_method[mode](
                thumb_tip=msg.thumb_tip,
                thumb_base=msg.thumb_base,
                index_finger=msg.index_finger,
                middle_finger=msg.middle_finger,
                ring_finger=msg.ring_finger,
                pinky_finger=msg.pinky_finger,
            )
        except ValueError as e:
            self.get_logger().error(f"hand control param error: {e}")

    # service callbacks
    def _enable_callback(self, request, response):
        try:
            if not self._check_arm_ready():
                response.success = False
                response.message = "Agx_arm is not connected"
                self.get_logger().warn("Agx_arm is not connected, cannot set enable state")
            elif request.data:
                response.success = bool(self._enable_arm(True) and self.enable_flag)
                if response.success:
                    record_feedback_loss(False)
                    self.feedback_loss_latched = False
                response.message = (
                    "Agx_arm enabled" if response.success else "Failed to enable Agx_arm"
                )
            else:
                response.success = True if self._enable_arm(False) else False
                response.message = (
                    "Agx_arm disabled" if response.success else "Failed to disable Agx_arm"
                )

        except Exception as e:
            response.success = False
            response.message = f"Exception occurred: {str(e)}"
            self.get_logger().error(f"Failed to set enable state: {str(e)}")
        return response

    def _move_home_callback(self, request, response):
        try:
            if not self._check_arm_ready():
                self.get_logger().warn("Agx_arm is not connected, cannot move to home position")
            elif not self.enable_flag:
                self.get_logger().warn("Agx_arm is not enabled, cannot move to home position")
            else:
                if self.is_mit_mode:
                    self.agx_arm.move_js([0] * self.arm_joint_count)
                else:
                    self.agx_arm.move_j([0] * self.arm_joint_count)
                if self._wait_motion_done():
                    self.get_logger().info("Agx_arm moved to home position successfully")
        except Exception as e:
            self.get_logger().error(f"Failed to move to home position: {str(e)}")
        return response

    def _control_gate_callback(self, request, response):
        if request.data and (self.feedback_loss_latched or feedback_recovery_required()):
            response.success = False
            response.message = "通信曾中断，请先人工恢复使能"
            return response
        if request.data and (self.drag_teach_active or self.servo_active):
            response.success = False
            response.message = "拖动示教期间禁止打开控制门"
            return response
        if request.data:
            try:
                # Recovery may have changed the firmware setting after driver startup.
                self.agx_arm.set_speed_percent(self.speed_percent or 100)
            except Exception as exc:
                self.control_enabled = False
                response.success = False
                response.message = str(exc)
                return response
        self.control_enabled = request.data
        self._control_gate_block_logged = False
        state = "opened" if request.data else "closed"
        response.success = True
        response.message = f"External control gate {state}"
        self.get_logger().info(response.message)
        return response

    def _emergency_stop_callback(self, request, response):
        """Emergency stop: use is_switch_seamlessly flag to decide MIT vs move_j."""
        try:
            if not self._check_arm_ready():
                self.get_logger().warn("Agx_arm is not connected, cannot perform emergency stop")
                return response
            if not self.enable_flag:
                self.get_logger().warn("Agx_arm is not enabled, cannot perform emergency stop")
                return response

            js = self.agx_arm.get_joint_angles()
            if js is None or js.hz <= 0:
                self.get_logger().warn("No valid joint angles, cannot perform emergency stop")
                return response

            q = list(js.msg)
            if not self.is_switch_seamlessly:
                self.agx_arm.move_js(q)
                self.is_mit_mode = True
            else:
                self.agx_arm.move_j(q)
                self.is_mit_mode = False
            self.get_logger().info(f"Emergency stop command sent to {self.arm_type}")
        except Exception as e:
            self.get_logger().error(f"Emergency stop failed: {e}")
        return response

    def _exit_teach_mode_callback(self, request, response):
        try:
            arm_status = self.agx_arm.get_arm_status()
            if not self.is_piper:
                self.get_logger().warn("exit teach mode just piper series supported")
                return response

            if self.is_mit_mode or (
                arm_status is not None
                and arm_status.msg.ctrl_mode == self.agx_arm.ARM_STATUS.CtrlMode.TEACHING_MODE
            ):
                self.agx_arm.move_js([0] * self.arm_joint_count)
                time.sleep(2)
                self.agx_arm.electronic_emergency_stop()
                self.agx_arm.move_j([0] * self.arm_joint_count)
                time.sleep(0.3)
                self.agx_arm.reset()
                time.sleep(0.5)
                self._enable_arm(True)
                self.agx_arm.move_j([0] * self.arm_joint_count)
                self.is_mit_mode = False
                self.get_logger().info("Exited teach mode successfully")
            else:
                self.get_logger().info("Agx_arm is not in teach mode")
        except Exception as e:
            self.get_logger().error(f"Failed to exit teach mode: {e}")
        return response


def main(args=None):
    rclpy.init(args=args)

    try:
        node = AgxArmRosNode()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"Error occurred: {e}")
    finally:
        rclpy.shutdown()


if __name__ == "__main__":
    main()
