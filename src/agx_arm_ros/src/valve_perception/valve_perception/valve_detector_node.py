"""ROS 2 image subscriber and valve detection publisher."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.valve_detector_node')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)

import json
import os
import time
from agx_studio_common.frame_budget import FrameBudget
from agx_studio_common.mode import load_ros_mode
from collections import deque
from typing import List

import cv2
import numpy as np
from cv_bridge import CvBridge, CvBridgeError
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import CameraInfo, Image
from std_msgs.msg import String
from std_srvs.srv import Trigger
try:
    from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose
    HAS_VISION_MSGS = True
except ImportError:
    # Keep bring-up usable on minimal Jetson images. JSON remains available.
    HAS_VISION_MSGS = False

from valve_perception.detector import ValveDetection, ValveTracker
from valve_perception.xyz_window import TopScoreXYZWindow


class ValveDetectorNode(Node):
    def __init__(self):
        super().__init__('valve_detector')
        self.startup_mode = load_ros_mode(self.get_logger(), strict=False)
        self.declare_parameter('image_topic', '/camera/color/image_raw')
        self.declare_parameter('detections_topic', '~/detections')
        self.declare_parameter('annotated_image_topic', '~/image_annotated')
        self.declare_parameter('json_topic', '~/detections_json')
        self.declare_parameter('max_processing_hz', 15.0)
        self._frame_budget = FrameBudget(float(self.get_parameter('max_processing_hz').value))
        cv2.setNumThreads(1)
        self.declare_parameter('min_radius_px', 12)
        self.declare_parameter('max_radius_px', 0)
        self.declare_parameter('min_score', 0.35)
        self.declare_parameter('max_detections', 10)
        self.declare_parameter('publish_annotated_image', True)
        self.declare_parameter('depth_topic', '/camera/depth/image_raw')
        self.declare_parameter('camera_info_topic', '/camera/depth/camera_info')
        self.declare_parameter('depth_sample_radius_px', 25)
        self.declare_parameter('xyz_window_s', 3.0)
        self.declare_parameter('xyz_top_fraction', 0.20)
        self.declare_parameter('xyz_min_valid_samples', 10)
        self.declare_parameter('xyz_max_latest_age_s', 0.5)
        self.declare_parameter('xyz_max_pixel_span_px', 25.0)

        self.bridge = CvBridge()
        image_topic = str(self.get_parameter('image_topic').value)
        self.min_radius = int(self.get_parameter('min_radius_px').value)
        self.max_radius = int(self.get_parameter('max_radius_px').value)
        self.min_score = float(self.get_parameter('min_score').value)
        self.max_detections = int(self.get_parameter('max_detections').value)
        self.tracker = ValveTracker(self.min_radius, self.max_radius, self.min_score)
        self.publish_annotated = bool(self.get_parameter('publish_annotated_image').value)
        depth_topic = str(self.get_parameter('depth_topic').value)
        camera_info_topic = str(self.get_parameter('camera_info_topic').value)
        self.depth_sample_radius = int(self.get_parameter('depth_sample_radius_px').value)
        self.depth_frames = deque(maxlen=12)
        self.camera_info = None
        self.xyz_window = TopScoreXYZWindow(
            window_s=float(self.get_parameter('xyz_window_s').value),
            top_fraction=float(self.get_parameter('xyz_top_fraction').value),
            min_valid_samples=int(self.get_parameter('xyz_min_valid_samples').value),
            max_latest_age_s=float(self.get_parameter('xyz_max_latest_age_s').value),
            max_pixel_span_px=float(self.get_parameter('xyz_max_pixel_span_px').value),
        )

        detections_topic = str(self.get_parameter('detections_topic').value)
        annotated_topic = str(self.get_parameter('annotated_image_topic').value)
        json_topic = str(self.get_parameter('json_topic').value)
        detection_type = Detection2DArray if HAS_VISION_MSGS else String
        self.detection_pub = self.create_publisher(detection_type, detections_topic, 10)
        self.json_pub = self.create_publisher(String, json_topic, 10)
        self.annotated_pub = self.create_publisher(Image, annotated_topic, 10)
        self.async_camera = None
        mode = os.environ.get('AGX_VISION_MODE', 'sync')
        if mode != 'sync':
            from .async_camera import AsyncCamera
            self.async_camera = AsyncCamera(self, mode)
            self.async_camera.connect()
            self.get_logger().info('Vision mode: ' + mode)
            return
        self.image_sub = self.create_subscription(Image, image_topic, self._image_callback, 1)
        self.depth_sub = self.create_subscription(Image, depth_topic, self._depth_callback, 10)
        self.camera_info_sub = self.create_subscription(
            CameraInfo, camera_info_topic, self._camera_info_callback, 10)
        self.xyz_query_service = self.create_service(
            Trigger, '~/get_xyz_3s', self._get_xyz_3s)
        self.get_logger().info(f'Valve detector subscribed to {image_topic}')
        self.get_logger().info(f'Depth: {depth_topic}; camera info: {camera_info_topic}')

    def _depth_callback(self, msg: Image):
        try:
            depth = self.bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough')
            stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
            self.depth_frames.append((stamp, msg.header.frame_id, msg.encoding, depth))
        except CvBridgeError as exc:
            self.get_logger().warning(f'Cannot convert depth image: {exc}')

    def _camera_info_callback(self, msg: CameraInfo):
        if msg.k[0] > 0.0 and msg.k[4] > 0.0:
            self.camera_info = msg

    def _nearest_depth(self, color_msg: Image):
        if not self.depth_frames:
            return None
        stamp = color_msg.header.stamp.sec + color_msg.header.stamp.nanosec * 1e-9
        matched = min(self.depth_frames, key=lambda item: abs(item[0] - stamp))
        if (abs(matched[0] - stamp) > 0.12
                or matched[1] != color_msg.header.frame_id
                or matched[3].shape[:2] != (color_msg.height, color_msg.width)):
            return None
        return matched

    def _center_xyz(self, item: ValveDetection, depth_record):
        if depth_record is None or self.camera_info is None:
            return None
        _, depth_frame, depth_encoding, depth = depth_record
        if self.camera_info.header.frame_id != depth_frame:
            return None
        if depth.ndim != 2:
            return None
        cx = int(round(item.x + item.width / 2.0))
        cy = int(round(item.y + item.height / 2.0))
        if not (0 <= cy < depth.shape[0] and 0 <= cx < depth.shape[1]):
            return None
        radius = max(1, self.depth_sample_radius)
        y0, y1 = max(0, cy - radius), min(depth.shape[0], cy + radius + 1)
        x0, x1 = max(0, cx - radius), min(depth.shape[1], cx + radius + 1)
        sample = np.asarray(depth[y0:y1, x0:x1], dtype=np.float32)
        sample = sample[np.isfinite(sample) & (sample > 0.0)]
        if sample.size == 0:
            return None
        z = float(np.median(sample))
        if depth_encoding.upper() in ('16UC1', 'MONO16'):
            z /= 1000.0
        fx, fy = float(self.camera_info.k[0]), float(self.camera_info.k[4])
        px, py = float(self.camera_info.k[2]), float(self.camera_info.k[5])
        return {'x': (cx - px) * z / fx, 'y': (cy - py) * z / fy,
                'z': z, 'pixel_x': cx, 'pixel_y': cy,
                'frame_id': depth_frame}

    def _get_xyz_3s(self, _request, response):
        result, reason = self.xyz_window.query()
        response.success = result is not None
        response.message = json.dumps(
            result if result is not None else {'error': reason, 'window_s': 3.0},
            ensure_ascii=False,
        )
        return response

    def _image_callback(self, msg: Image):
        if not self._frame_budget.admit('color', time.monotonic()):
            return
        try:
            image = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
        except CvBridgeError as exc:
            self.get_logger().warning(f'Cannot convert image: {exc}')
            return

        detections = self.tracker.update(image)
        depth_record = self._nearest_depth(msg)
        centers = {id(item): self._center_xyz(item, depth_record)
                   for item in detections}
        for item in detections:
            xyz = centers[id(item)]
            if xyz is not None:
                self.xyz_window.add(item.score, xyz)
        payload = self._to_json(detections, centers)
        if HAS_VISION_MSGS:
            detection_msg = Detection2DArray()
            detection_msg.header = msg.header
            detection_msg.detections = [self._to_ros_detection(item) for item in detections]
            self.detection_pub.publish(detection_msg)
        else:
            self.detection_pub.publish(String(data=json.dumps(payload)))
        self.json_pub.publish(String(data=json.dumps(payload)))

        if self.publish_annotated:
            annotated = image.copy()
            for item in detections:
                center = (item.x + item.width // 2,
                          item.y + item.height // 2)
                axes = (max(2, item.width // 2),
                        max(2, item.height // 2))
                cv2.ellipse(annotated, center, axes, 0, 0, 360,
                            (0, 220, 0), 3)
                cv2.drawMarker(annotated, center, (0, 0, 255),
                              cv2.MARKER_CROSS, 18, 3)
                xyz = centers[id(item)]
                label = f'valve {item.score:.2f}'
                if xyz:
                    label += f" XYZ {xyz['x']:.3f},{xyz['y']:.3f},{xyz['z']:.3f}m"
                cv2.putText(annotated, label,
                            (item.x, max(18, center[1] - axes[1] - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 220, 0), 2)
            try:
                self.annotated_pub.publish(self.bridge.cv2_to_imgmsg(annotated, encoding='bgr8'))
            except CvBridgeError as exc:
                self.get_logger().warning(f'Cannot publish annotated image: {exc}')

    @staticmethod
    def _to_ros_detection(item: ValveDetection):
        detection = Detection2D()
        # vision_msgs/BoundingBox2D.center is geometry_msgs/Pose2D.
        detection.bbox.center.x = item.x + item.width / 2.0
        detection.bbox.center.y = item.y + item.height / 2.0
        detection.bbox.size_x = float(item.width)
        detection.bbox.size_y = float(item.height)
        hypothesis = ObjectHypothesisWithPose()
        hypothesis.hypothesis.class_id = 'valve'
        hypothesis.hypothesis.score = item.score
        detection.results = [hypothesis]
        return detection

    @staticmethod
    def _to_json(detections: List[ValveDetection], centers=None):
        centers = centers or {}
        return [
            {'class_id': 'valve', 'score': item.score,
             'x': item.x, 'y': item.y, 'width': item.width, 'height': item.height,
             'center_xyz_m': centers.get(id(item))}
            for item in detections
        ]


def main(args=None):
    import rclpy
    rclpy.init(args=args)
    node = ValveDetectorNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        _exception_logger.warning('valve_detector_node.main: exception handled (details omitted)')
        pass
    finally:
        if node.async_camera is not None:
            node.async_camera.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
