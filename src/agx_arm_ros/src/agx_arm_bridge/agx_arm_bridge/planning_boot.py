"""Initialize the planning controller at measured, stationary joint positions.

This node never commands the arm. It samples feedback before launching MoveIt.
"""
import math
from agx_studio_common.mode import load_ros_mode
from agx_studio_common.site_config import load_site, validate_site
from dataclasses import replace
import os
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import rclpy
import yaml
from rclpy.node import Node
from sensor_msgs.msg import JointState
from agx_arm_msgs.msg import AgxArmStatus
from ament_index_python.packages import get_package_share_directory
from agx_arm_bridge.planning_recovery import publish_status

SEED_TIMEOUT_SECONDS = 15.0
STABLE_SECONDS = 2.0


def validate_positions(names, positions, limits, effector_type="agx_gripper"):
    if len(names) != len(positions) or len(set(names)) != len(names):
        raise ValueError('Invalid joint feedback dimensions')
    angles = dict(zip(names, positions))
    for name, (lower, upper) in limits.items():
        value = angles.get(name)
        if value is None or not math.isfinite(value):
            raise ValueError(f'{name} 关节反馈无效')
        if not lower <= value <= upper:
            raise ValueError(f'{name}={math.degrees(value):.3f}° 超出限位 '
                             f'[{math.degrees(lower):.3f}°, {math.degrees(upper):.3f}°]，等待回到范围内')
    if effector_type == 'none':
        return {name: float(angles[name]) for name in limits}
    grip = angles.get('gripper')
    if grip is None or not math.isfinite(grip) or not 0 <= grip <= .1:
        raise ValueError('Missing/invalid gripper feedback')
    return {name: float(angles[name]) for name in [*limits, 'gripper']}


class Seed(Node):
    def __init__(self):
        super().__init__('agx_planning_seed')
        self.startup_mode = load_ros_mode(self.get_logger(), strict=False)
        site = load_site()
        self.site = validate_site(replace(site,
            arm_type=self.declare_parameter('arm_type', site.arm_type).value,
            effector_type=self.declare_parameter('effector_type', site.effector_type).value))
        self.joints = None
        self.status = None
        self.joint_at = self.status_at = 0.
        self.create_subscription(JointState, '/feedback/joint_states', self._joints, 10)
        self.create_subscription(AgxArmStatus, '/feedback/arm_status', self._status, 10)

    def _joints(self, msg):
        self.joints = msg
        self.joint_at = time.monotonic()

    def _status(self, msg):
        self.status = msg
        self.status_at = time.monotonic()


def main(args=None):
    rclpy.init(args=args)
    node = Seed()
    site = node.site
    source = Path(get_package_share_directory('agx_arm_description')) / 'agx_arm_urdf/nero/urdf/nero_description.urdf'
    limits = {j.attrib['name']: (float(j.find('limit').attrib['lower']), float(j.find('limit').attrib['upper']))
              for j in ET.parse(source).findall('joint') if j.attrib['type'] == 'revolute'}
    stable_since = None
    baseline = None
    seed = None
    deadline = time.monotonic()+SEED_TIMEOUT_SECONDS
    last_reason = ''
    last_report = 0.0
    publish_status('waiting', '正在读取当前关节反馈')
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=.05)
            now = time.monotonic()
            try:
                if now-node.joint_at > .5 or now-node.status_at > .5:
                    raise ValueError('等待新鲜的机械臂反馈')
                if node.status.err_status or node.status.arm_status != 0 or node.status.motion_status != 0 or any(node.status.communication_status_joint):
                    raise ValueError(f'等待正常机械臂状态：状态 {node.status.arm_status}，运动 {node.status.motion_status}，故障 {node.status.err_status}')
                # The Nero speed feedback jitters around zero even with stable
                # encoder positions. Require both a coarse speed guard and a
                # tighter two-second measured-position stability window.
                velocities = node.joints.velocity
                if site.effector_type == 'none':
                    feedback = dict(zip(node.joints.name, velocities))
                    velocities = [feedback.get(name, float('nan')) for name in limits]
                if any(not math.isfinite(v) or abs(v) > .1 for v in velocities):
                    raise ValueError('等待机械臂停稳：关节速度仍超出阈值')
                seed = validate_positions(node.joints.name, node.joints.position, limits, site.effector_type)
                if baseline is None or max(abs(seed[k]-baseline[k]) for k in seed) > .0008:
                    baseline, stable_since = seed, now
                if now-last_report >= 1.0:
                    publish_status('stabilizing', '关节已在限位内，正在确认连续停稳 2 秒')
                    last_report, last_reason = now, ''
                if now-stable_since >= STABLE_SECONDS:
                    break
            except ValueError as exc:
                baseline = stable_since = None
                reason = str(exc)
                if now-last_report >= 1.0:
                    publish_status('blocked' if '超出限位' in reason or now>=deadline else 'waiting', reason)
                    if reason != last_reason:
                        node.get_logger().warning(reason)
                    last_report = now
                last_reason = reason
        else:
            return  # Shutdown; invalid feedback never starts a restart loop.
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
    with tempfile.NamedTemporaryFile(mode='w', prefix='agx_measured_initial_', suffix='.yaml', delete=False) as f:
        yaml.safe_dump({'initial_positions': seed}, f)
        name = f.name
    print('Planning controller initialized from measured joints: '+str(seed), flush=True)
    publish_status('launching', '关节同步完成，正在启动 MoveIt')
    os.execvp('ros2', ['ros2', 'launch', 'agx_arm_moveit', 'demo.launch.py',
                      'arm_type:='+site.arm_type, 'effector_type:='+site.effector_type, 'follow:=true',
                      'auto_control_gate:=true', 'use_rviz:=false', 'initial_positions_file:='+name])
