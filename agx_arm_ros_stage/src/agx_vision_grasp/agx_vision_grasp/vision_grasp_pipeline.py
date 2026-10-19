"""Camera -> TF -> MoveIt grasp pipeline.

The default detector is intentionally geometry-only: it selects the elevated
part of an ROI from a PointCloud2. This gives a deterministic integration
test path and keeps object-class recognition replaceable. It does not claim
that arbitrary objects are recognized or that a real grasp is safe.
"""

import math
import threading
import copy
from typing import Optional, Sequence, Tuple

import rclpy
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node

from builtin_interfaces.msg import Duration as DurationMsg
from control_msgs.action import FollowJointTrajectory
from geometry_msgs.msg import PoseStamped
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import (
    BoundingVolume,
    Constraints,
    OrientationConstraint,
    PositionConstraint,
)
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from shape_msgs.msg import SolidPrimitive
from std_srvs.srv import SetBool
from tf2_ros import Buffer, TransformException, TransformListener
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from visualization_msgs.msg import Marker


class VisionGraspPipeline(Node):
    def __init__(self):
        super().__init__('vision_grasp_pipeline')
        self._declare_parameters()
        self._load_parameters()

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.latest_target: Optional[PoseStamped] = None
        self._last_detection_ns = 0
        self._busy = False

        self.target_pub = self.create_publisher(PoseStamped, '~/target_pose', 10)
        self.marker_pub = self.create_publisher(Marker, '~/target_marker', 10)
        self.status_pub = self.create_publisher(PoseStamped, '~/executed_target', 10)
        self.cloud_sub = self.create_subscription(
            PointCloud2, self.pointcloud_topic, self._cloud_callback, 10
        )
        self.execute_srv = self.create_service(SetBool, '~/execute', self._execute_callback)
        self.reset_srv = self.create_service(SetBool, '~/reset_target', self._reset_callback)
        self.move_client = ActionClient(self, MoveGroup, self.move_group_action)
        self.gripper_client = ActionClient(
            self, FollowJointTrajectory, self.gripper_action
        )
        self.get_logger().info(
            'Ready: pointcloud=%s, base=%s, ee=%s, allow_motion=%s',
            self.pointcloud_topic, self.base_frame, self.end_effector_link,
            self.allow_motion,
        )

    def _declare_parameters(self):
        defaults = {
            'pointcloud_topic': '/camera/depth/color/points',
            'camera_frame': 'camera_color_optical_frame',
            'base_frame': 'base_link',
            'end_effector_link': 'tcp_link',
            'planning_group': 'arm',
            'move_group_action': 'move_action',
            'gripper_action': 'gripper_controller/follow_joint_trajectory',
            'detection_rate_hz': 5.0,
            'min_points': 30,
            'max_points': 12000,
            'voxel_size': 0.008,
            'roi_x_min': -1.0, 'roi_x_max': 1.0,
            'roi_y_min': -1.0, 'roi_y_max': 1.0,
            'roi_z_min': 0.15, 'roi_z_max': 2.5,
            'min_object_height': 0.025,
            'table_percentile': 15.0,
            'tf_timeout_sec': 0.5,
            'target_position_tolerance': 0.012,
            'target_orientation_tolerance': 0.08,
            'approach_distance': 0.10,
            'retreat_distance': 0.12,
            'grasp_orientation_xyzw': [0.0, 1.0, 0.0, 0.0],
            'allow_motion': False,
            'allow_gripper_motion': False,
            'gripper_open_position': 0.08,
            'gripper_close_position': 0.0,
            'gripper_joint_name': 'gripper',
            'motion_velocity_scale': 0.15,
            'motion_acceleration_scale': 0.15,
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)

    def _load_parameters(self):
        get = lambda name: self.get_parameter(name).value
        for name in (
            'pointcloud_topic', 'camera_frame', 'base_frame', 'end_effector_link',
            'planning_group', 'move_group_action', 'gripper_action',
            'gripper_joint_name',
        ):
            setattr(self, name, str(get(name)))
        for name in (
            'detection_rate_hz', 'voxel_size', 'roi_x_min', 'roi_x_max',
            'roi_y_min', 'roi_y_max', 'roi_z_min', 'roi_z_max',
            'min_object_height', 'table_percentile', 'tf_timeout_sec',
            'target_position_tolerance', 'target_orientation_tolerance',
            'approach_distance', 'retreat_distance', 'gripper_open_position',
            'gripper_close_position', 'motion_velocity_scale',
            'motion_acceleration_scale',
        ):
            setattr(self, name, float(get(name)))
        for name in ('min_points', 'max_points'):
            setattr(self, name, int(get(name)))
        self.grasp_orientation_xyzw = [float(v) for v in get('grasp_orientation_xyzw')]
        if len(self.grasp_orientation_xyzw) != 4:
            raise ValueError('grasp_orientation_xyzw must contain four values')
        self.allow_motion = bool(get('allow_motion'))
        self.allow_gripper_motion = bool(get('allow_gripper_motion'))

    def _cloud_callback(self, msg: PointCloud2):
        now_ns = self.get_clock().now().nanoseconds
        period_ns = int(1e9 / max(self.detection_rate_hz, 0.1))
        if now_ns - self._last_detection_ns < period_ns:
            return
        self._last_detection_ns = now_ns
        points = []
        for point in point_cloud2.read_points(
            msg, field_names=('x', 'y', 'z'), skip_nans=True
        ):
            x, y, z = (float(point[0]), float(point[1]), float(point[2]))
            if (self.roi_x_min <= x <= self.roi_x_max and
                    self.roi_y_min <= y <= self.roi_y_max and
                    self.roi_z_min <= z <= self.roi_z_max):
                points.append((x, y, z))
                if len(points) >= self.max_points:
                    break
        if len(points) < self.min_points:
            return
        target = self._estimate_target(points, msg.header.frame_id or self.camera_frame)
        if target is None:
            return
        try:
            transformed = self.tf_buffer.transform(
                target, self.base_frame,
                timeout=Duration(seconds=self.tf_timeout_sec),
            )
        except TransformException as exc:
            self.get_logger().warn('TF %s -> %s unavailable: %s',
                                   target.header.frame_id, self.base_frame, exc)
            return
        self.latest_target = transformed
        self.target_pub.publish(transformed)
        self.marker_pub.publish(self._make_marker(transformed))

    def _estimate_target(self, points, frame_id: str) -> Optional[PoseStamped]:
        zs = sorted(p[2] for p in points)
        idx = max(0, min(len(zs) - 1, int(len(zs) * self.table_percentile / 100.0)))
        table_z = zs[idx]
        elevated = [p for p in points if p[2] > table_z + self.min_object_height]
        if len(elevated) < self.min_points:
            return None
        # A coarse voxel centroid prevents dense regions from dominating the pose.
        voxels = {}
        for x, y, z in elevated:
            key = (math.floor(x / self.voxel_size),
                   math.floor(y / self.voxel_size),
                   math.floor(z / self.voxel_size))
            voxels[key] = (x, y, z)
        sample = list(voxels.values())
        cx = sum(p[0] for p in sample) / len(sample)
        cy = sum(p[1] for p in sample) / len(sample)
        cz = sum(p[2] for p in sample) / len(sample)
        pose = PoseStamped()
        pose.header.frame_id = frame_id
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.pose.position.x = cx
        pose.pose.position.y = cy
        pose.pose.position.z = cz
        pose.pose.orientation.x = self.grasp_orientation_xyzw[0]
        pose.pose.orientation.y = self.grasp_orientation_xyzw[1]
        pose.pose.orientation.z = self.grasp_orientation_xyzw[2]
        pose.pose.orientation.w = self.grasp_orientation_xyzw[3]
        return pose

    def _make_marker(self, pose: PoseStamped) -> Marker:
        marker = Marker()
        marker.header = pose.header
        marker.ns = 'vision_grasp'
        marker.id = 1
        marker.type = Marker.ARROW
        marker.action = Marker.ADD
        marker.pose = pose.pose
        marker.scale.x = 0.12
        marker.scale.y = 0.025
        marker.scale.z = 0.025
        marker.color.r = 1.0
        marker.color.g = 0.2
        marker.color.a = 1.0
        marker.lifetime.sec = 1
        return marker

    def _execute_callback(self, request, response):
        if not request.data:
            response.success = True
            response.message = 'No motion requested.'
            return response
        if self._busy:
            response.success = False
            response.message = 'Pipeline is busy.'
            return response
        if self.latest_target is None:
            response.success = False
            response.message = 'No valid target pose yet.'
            return response
        self._busy = True
        threading.Thread(target=self._execute_sequence, daemon=True).start()
        response.success = True
        response.message = (
            'Sequence started in PLAN-ONLY mode.' if not self.allow_motion
            else 'Sequence started; motion execution is explicitly enabled.'
        )
        return response

    def _reset_callback(self, request, response):
        self.latest_target = None
        response.success = True
        response.message = 'Target cleared.'
        return response

    def _execute_sequence(self):
        try:
            target = self.latest_target
            approach = self._offset_pose(target, self.approach_distance)
            retreat = self._offset_pose(target, self.retreat_distance)
            self._move_to(approach, plan_only=not self.allow_motion)
            if self.allow_gripper_motion:
                self._send_gripper(self.gripper_open_position)
            self._move_to(target, plan_only=not self.allow_motion)
            if self.allow_gripper_motion:
                self._send_gripper(self.gripper_close_position)
            self._move_to(retreat, plan_only=not self.allow_motion)
            self.status_pub.publish(target)
            self.get_logger().info('Grasp sequence completed.')
        except Exception as exc:  # keep the ROS executor alive after one failed grasp
            self.get_logger().error('Grasp sequence failed: %s', exc)
        finally:
            self._busy = False

    def _offset_pose(self, pose: PoseStamped, distance: float) -> PoseStamped:
        result = PoseStamped()
        result.header = pose.header
        result.pose = copy.deepcopy(pose.pose)
        # The configured grasp orientation assumes tool Z points toward the object.
        result.pose.position.z += distance
        return result

    def _move_to(self, pose: PoseStamped, plan_only: bool):
        if not self.move_client.wait_for_server(timeout_sec=5.0):
            raise RuntimeError('MoveGroup action is unavailable')
        request = MoveGroup.Goal()
        request.request.group_name = self.planning_group
        request.request.num_planning_attempts = 3
        request.request.allowed_planning_time = 5.0
        request.request.max_velocity_scaling_factor = self.motion_velocity_scale
        request.request.max_acceleration_scaling_factor = self.motion_acceleration_scale
        request.request.goal_constraints = [self._pose_constraints(pose)]
        request.planning_options.plan_only = plan_only
        request.planning_options.replan = True
        future = self.move_client.send_goal_async(request)
        goal_handle = self._wait_future(future, 10.0)
        if not goal_handle.accepted:
            raise RuntimeError('MoveGroup rejected the goal')
        result = self._wait_future(goal_handle.get_result_async(), 30.0)
        if result.result.error_code.val != result.result.error_code.SUCCESS:
            raise RuntimeError(f'MoveIt error code {result.result.error_code.val}')

    def _pose_constraints(self, pose: PoseStamped) -> Constraints:
        constraints = Constraints()
        position = PositionConstraint()
        position.header = pose.header
        position.link_name = self.end_effector_link
        primitive = SolidPrimitive()
        primitive.type = SolidPrimitive.BOX
        tol = self.target_position_tolerance
        primitive.dimensions = [2.0 * tol, 2.0 * tol, 2.0 * tol]
        position.constraint_region = BoundingVolume()
        position.constraint_region.primitives = [primitive]
        position.constraint_region.primitive_poses = [pose.pose]
        position.weight = 1.0
        orientation = OrientationConstraint()
        orientation.header = pose.header
        orientation.link_name = self.end_effector_link
        orientation.orientation = pose.pose.orientation
        orientation.absolute_x_axis_tolerance = self.target_orientation_tolerance
        orientation.absolute_y_axis_tolerance = self.target_orientation_tolerance
        orientation.absolute_z_axis_tolerance = self.target_orientation_tolerance
        orientation.weight = 1.0
        constraints.position_constraints = [position]
        constraints.orientation_constraints = [orientation]
        return constraints

    def _send_gripper(self, position: float):
        if not self.gripper_client.wait_for_server(timeout_sec=5.0):
            raise RuntimeError('Gripper action is unavailable')
        goal = FollowJointTrajectory.Goal()
        trajectory = JointTrajectory()
        trajectory.joint_names = [self.gripper_joint_name]
        point = JointTrajectoryPoint()
        point.positions = [position]
        point.time_from_start = DurationMsg(sec=1)
        trajectory.points = [point]
        goal.trajectory = trajectory
        future = self.gripper_client.send_goal_async(goal)
        handle = self._wait_future(future, 10.0)
        if not handle.accepted:
            raise RuntimeError('Gripper action rejected the goal')
        self._wait_future(handle.get_result_async(), 10.0)

    @staticmethod
    def _wait_future(future, timeout_sec: float):
        """Wait for an rclpy Future without blocking the ROS executor thread."""
        done = threading.Event()
        future.add_done_callback(lambda _future: done.set())
        if not done.wait(timeout_sec):
            raise TimeoutError(f'ROS action future timed out after {timeout_sec}s')
        return future.result()


def main(args=None):
    rclpy.init(args=args)
    node = VisionGraspPipeline()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
