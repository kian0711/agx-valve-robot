#!/usr/bin/env python3
"""Plan or execute a supervised return to Nero's recorded startup joints.

Run on Jetson after sourcing ROS 2 Humble and agx_arm_ws/install/setup.bash.
Planning is the default; --execute explicitly sends the checked trajectory.
"""

import argparse
import json
import math
import time
import urllib.request
from pathlib import Path

import rclpy
from agx_arm_msgs.msg import AgxArmStatus
from moveit_msgs.action import ExecuteTrajectory
from moveit_msgs.msg import Constraints, JointConstraint
from moveit_msgs.srv import GetMotionPlan
from rclpy.action import ActionClient
from rclpy.node import Node
from sensor_msgs.msg import JointState

from valve_detector.arm_bridge import JOINT_LIMITS
from valve_detector.web_security import read_web_token
from valve_detector.motion_speed import model_speed_limits
from valve_detector.saved_pose import (
    validate_path, POSE_VELOCITY_SCALING, POSE_ACCELERATION_SCALING,
)


JOINTS = [f"joint{i}" for i in range(1, 8)]
INITIAL_FILE = Path("/home/dog/nero_autostart/initial_position.json")
WEB = "http://127.0.0.1:8082"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def web_json(path):
    if path not in ('/api/chassis/state', '/api/arm/status'):
        raise ValueError('unsupported local status endpoint')
    request = urllib.request.Request(WEB + path,
        headers={'Authorization': 'Bearer ' + read_web_token()})
    with OPENER.open(request, timeout=5) as response:
        return json.load(response)


def read_target(pose_id='initial'):
    from valve_detector.saved_pose import select_pose
    return select_pose({'pose_id':pose_id}, JOINT_LIMITS)[2]


def stopped_chassis():
    chassis = web_json('/api/chassis/state')
    state = chassis.get('state') or {}
    estop = state.get('estop') or {}
    if not chassis.get('connected') or not estop.get('available') or estop.get('active') or (state.get('nav_serial') or {}).get('active'):
        raise RuntimeError('底盘连接、导航或急停状态不允许回位')
    return chassis


class ReturnClient(Node):
    def __init__(self):
        super().__init__("codex_return_initial_pose")
        self.joints = None
        self.status = None
        self.joints_at = 0.0
        self.status_at = 0.0
        self.create_subscription(JointState, "/feedback/joint_states", self.on_joints, 10)
        self.create_subscription(AgxArmStatus, "/feedback/arm_status", self.on_status, 10)
        self.planner = self.create_client(GetMotionPlan, "/plan_kinematic_path")
        self.execute_client = ActionClient(self, ExecuteTrajectory, "/execute_trajectory")

    def on_joints(self, message):
        self.joints = message
        self.joints_at = time.monotonic()

    def on_status(self, message):
        self.status = message
        self.status_at = time.monotonic()

    def actual(self):
        rclpy.spin_once(self, timeout_sec=0.1)
        now = time.monotonic()
        if self.joints is None or self.status is None or min(self.joints_at, self.status_at) < now - 0.8:
            raise RuntimeError("机械臂反馈不新鲜")
        if self.status.err_status or any(self.status.communication_status_joint):
            raise RuntimeError(f"机械臂故障或通信异常：{self.status.err_status}")
        if self.status.ctrl_mode != 1:
            raise RuntimeError("机械臂不在轨迹控制模式 1")
        actual = dict(zip(self.joints.name, self.joints.position))
        if any(name not in actual or not math.isfinite(actual[name]) for name in JOINTS):
            raise RuntimeError("缺少有效七关节反馈")
        return actual

    def wait_feedback(self):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.1)
            if self.joints is not None and self.status is not None:
                return self.actual()
        raise RuntimeError("等待机械臂反馈超时")

    def plan(self, target, speed_deg_s=9.):
        actual = self.wait_feedback()
        if not self.planner.wait_for_service(timeout_sec=5):
            raise RuntimeError("MoveIt 关节规划服务未就绪")
        request = GetMotionPlan.Request()
        plan = request.motion_plan_request
        plan.group_name = "arm"
        plan.start_state.joint_state = self.joints
        plan.start_state.is_diff = True
        plan.allowed_planning_time = 5.0
        plan.num_planning_attempts = 3
        plan.max_velocity_scaling_factor = POSE_VELOCITY_SCALING
        plan.max_acceleration_scaling_factor = POSE_ACCELERATION_SCALING
        constraints = Constraints()
        constraints.joint_constraints = [
            JointConstraint(
                joint_name=name,
                position=target[name],
                tolerance_above=0.0001,
                tolerance_below=0.0001,
                weight=1.0,
            ) for name in JOINTS
        ]
        plan.goal_constraints = [constraints]
        future = self.planner.call_async(request)
        rclpy.spin_until_future_complete(self, future, timeout_sec=12)
        if not future.done() or future.result() is None:
            raise RuntimeError("规划超时")
        response = future.result().motion_plan_response
        if response.error_code.val != 1:
            raise RuntimeError(f"MoveIt 规划失败：{response.error_code.val}")
        trajectory = response.trajectory.joint_trajectory
        first, seconds, scale = validate_path(trajectory, target, actual, JOINT_LIMITS, speed_deg_s, model_speed_limits())
        for point in trajectory.points:
            nanoseconds = round((point.time_from_start.sec + point.time_from_start.nanosec / 1e9) * scale * 1e9)
            point.time_from_start.sec, point.time_from_start.nanosec = divmod(nanoseconds, 1_000_000_000)
            point.velocities = [value / scale for value in point.velocities]
            point.accelerations = [value / scale**2 for value in point.accelerations]
        print(json.dumps({"planned": True, "points": len(trajectory.points), "duration_s": round(seconds * scale, 1), "max_start_error_rad": round(max(abs(first[n] - actual[n]) for n in JOINTS), 6)}, ensure_ascii=False), flush=True)
        return response.trajectory, first, seconds * scale

    def execute(self, robot_trajectory, first, duration, target):
        if not self.execute_client.wait_for_server(timeout_sec=5):
            raise RuntimeError("MoveIt 执行 Action 未就绪")
        actual = self.actual()
        if max(abs(first[n] - actual[n]) for n in JOINTS) > 0.008:
            raise RuntimeError("真实关节与轨迹起点偏离，请重新规划")
        state = web_json("/api/arm/status")
        chassis = stopped_chassis()
        pose = chassis.get("pose") or {}
        telemetry = state.get('telemetry') or {}
        if not state.get("execution_ready") or not telemetry.get('fresh') or telemetry.get('error') or telemetry.get("busy") or telemetry.get('holding') or telemetry.get('controller_active') or (state.get('saved_pose') or {}).get('active'):
            raise RuntimeError("Web 机械臂执行状态未就绪")
        if chassis.get("state", {}).get("nav_serial", {}).get("active") or chassis.get("state", {}).get("estop", {}).get("active"):
            raise RuntimeError("底盘导航或急停状态不允许执行")
        goal = ExecuteTrajectory.Goal()
        goal.trajectory = robot_trajectory
        sent = self.execute_client.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, sent, timeout_sec=8)
        if not sent.done() or sent.result() is None or not sent.result().accepted:
            raise RuntimeError("控制器拒绝执行轨迹")
        handle = sent.result()
        result_future = handle.get_result_async()
        deadline = time.monotonic() + duration + 25
        next_check = 0.0
        try:
            while not result_future.done() and time.monotonic() < deadline:
                self.actual()
                if time.monotonic() >= next_check:
                    current = stopped_chassis()
                    current_pose = current.get("pose") or {}
                    nav = current.get("state", {})
                    if nav.get("nav_serial", {}).get("active") or nav.get("estop", {}).get("active") or (
                        pose and current_pose and math.hypot(current_pose["x"] - pose["x"], current_pose["y"] - pose["y"]) > 0.15
                    ):
                        raise RuntimeError("底盘移动或急停状态变化")
                    next_check = time.monotonic() + 1.0
            if not result_future.done() or result_future.result() is None:
                raise RuntimeError("轨迹执行超时")
            result = result_future.result().result
            if result.error_code.val != 1:
                raise RuntimeError(f"MoveIt 执行失败：{result.error_code.val}")
            stable_since = None
            verify_deadline = time.monotonic() + 15
            while time.monotonic() < verify_deadline:
                actual = self.actual()
                error = max(abs(actual[name] - target[name]) for name in JOINTS)
                if error <= math.radians(0.15):
                    stable_since = stable_since or time.monotonic()
                    if time.monotonic() - stable_since >= 0.8:
                        from agx_studio_common.stop_trace import trace_stop
                        trace_stop(self, 'feedback_standstill', kind='planning_oneshot')
                        print(json.dumps({"arrived": True, "max_error_deg": round(math.degrees(error), 4), "actual_deg": [round(math.degrees(actual[n]), 3) for n in JOINTS]}, ensure_ascii=False), flush=True)
                        return
                else:
                    stable_since = None
            raise RuntimeError("真实关节未稳定到所选记录位置")
        except BaseException:
            cancel = handle.cancel_goal_async()
            rclpy.spin_until_future_complete(self, cancel, timeout_sec=3)
            raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument('--speed-deg-s', type=float, default=9.)
    parser.add_argument('--pose-id', default='initial')
    args = parser.parse_args()
    from valve_detector.motion_speed import positive_speed
    args.speed_deg_s=positive_speed(args.speed_deg_s, '关节速度 °/s')
    target = read_target(args.pose_id)
    rclpy.init()
    node = ReturnClient()
    try:
        trajectory, first, duration = node.plan(target,args.speed_deg_s)
        if args.execute:
            node.execute(trajectory, first, duration, target)
        else:
            print("仅规划；使用 --execute 才发送运动轨迹。", flush=True)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
