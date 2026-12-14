"""ROS callbacks for the optional single-worker detector. No hardware commands."""
import hashlib
import math
import time
import uuid

from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, Image
from std_srvs.srv import Trigger

from .async_vision import AsyncVision, _stamp_ns
from .vision_v1 import ColorFrame, RegisteredDepth, MAX_AGE_NS, PAIR_NS


def calibration(info):
    k = tuple(float(x) for x in info.k)
    if (not info.width or not info.height or not info.header.frame_id
            or not all(math.isfinite(v) for v in (*k, *info.d))
            or k[0] <= 0 or k[4] <= 0 or k[8] != 1
            or not 0 < k[2] < info.width or not 0 < k[5] < info.height):
        raise ValueError("Invalid optical calibration")
    data = (info.header.frame_id, info.width, info.height, k, tuple(info.d),
            info.distortion_model, tuple(info.r), tuple(info.p))
    return hashlib.sha256(repr(data).encode()).hexdigest()


class AsyncCamera:
    """Only the ROS executor thread consumes and publishes completed work."""

    def __init__(self, node, mode, *, clock=time.monotonic_ns, wall=time.time_ns):
        if mode not in ("async-rgb", "async-rgbd"):
            raise ValueError("Unknown async detector mode")
        self.node, self.mode = node, mode
        self.clock, self.wall = clock, wall
        self.worker = self.info = self.last_depth = self.depth_info = None
        self.seq = self.last_stamp = self.info_received = 0
        self.frame = "camera_color_optical_frame"
        self.ready_logged = self.depth_logged = False
        self.sources = None

    def connect(self):
        # AsyncVision currently implements only the validated, deployed detector preset.
        expected = dict(min_radius_px=35, max_radius_px=160, min_score=0.65, max_detections=1,
                        max_processing_hz=15.0, publish_annotated_image=True, depth_sample_radius_px=25,
                        xyz_window_s=3.0, xyz_top_fraction=0.20, xyz_min_valid_samples=10,
                        xyz_max_latest_age_s=0.5, xyz_max_pixel_span_px=25.0,
                        image_topic="/camera/color/image_raw", depth_topic="/camera/depth/image_raw")
        if any(self.node.get_parameter(k).value != v for k, v in expected.items()):
            raise ValueError("Unsupported async camera preset")
        latest = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.subs = [
            self.node.create_subscription(CameraInfo, "/camera/color/camera_info", self.on_info, latest),
            self.node.create_subscription(Image, expected["image_topic"], self.on_image, latest)]
        if self.mode == "async-rgbd":
            self.subs.append(self.node.create_subscription(
                CameraInfo, "/camera/depth/camera_info", self.on_depth_info, latest))
            self.subs.append(self.node.create_subscription(Image, expected["depth_topic"], self.on_depth, latest))
        self.sources = {}
        self.graph_timer = self.node.create_timer(0.5, self.check_sources)
        self.timer = self.node.create_timer(0.01, self.poll)
        self.service = self.node.create_service(Trigger, "~/get_xyz_3s", self.query)

    def check_sources(self):
        found = {}
        for sub in self.subs:
            peers = self.node.get_publishers_info_by_topic(sub.topic_name)
            if (len(peers) != 1 or peers[0].node_name != "camera"
                    or peers[0].node_namespace != "/camera"):
                found = {}
                break
            found[sub.topic_name] = bytes(peers[0].endpoint_gid)
        if self.sources != found:
            self.close()
            self.sources = found

    def close(self):
        if self.worker is not None:
            self.worker.close()
            self.worker = None
        self.info = self.last_depth = self.depth_info = None
        self.info_received = self.last_stamp = 0
        self.ready_logged = self.depth_logged = False

    def _recent(self, msg):
        stamp = _stamp_ns(msg)
        return (stamp > 0 and -20_000_000 <= self.wall() - stamp <= MAX_AGE_NS
                and msg.header.frame_id == self.frame and (msg.width, msg.height) == (640, 480))

    def on_info(self, info):
        now = self.clock()
        if self.sources == {}:
            return
        if not self._recent(info):
            if self.info is None or not self._recent(self.info):
                self.close()
            return
        if self.info is not None and _stamp_ns(info) < _stamp_ns(self.info):
            return
        try:
            identity = calibration(info)
        except ValueError:
            self.close()
            return
        if self.worker is not None and identity != self.identity:
            self.close()
        if self.worker is None:
            self.instance, self.identity = uuid.uuid4().hex, identity
            self.worker = AsyncVision(instance=self.instance, camera_frame=self.frame,
                                      calibration_id=identity, enabled=True, clock=self.clock)
        self.info, self.info_received = info, now
        if self.last_depth is not None:
            msg, received = self.last_depth
            self.last_depth = None
            if 0 <= now - received <= PAIR_NS:
                self._pair_depth(msg, received)

    def on_depth_info(self, info):
        if not self._recent(info):
            self.close()
            return
        self.depth_info = info
        if self.last_depth is not None:
            msg, received = self.last_depth
            self.last_depth = None
            if 0 <= self.clock() - received <= PAIR_NS:
                self._pair_depth(msg, received)

    def _pair_depth(self, msg, received):
        if (self.info is None or self.depth_info is None
                or _stamp_ns(msg) != _stamp_ns(self.depth_info)
                or abs(_stamp_ns(msg) - _stamp_ns(self.info)) > PAIR_NS
                or abs(received - self.info_received) > PAIR_NS):
            self.last_depth = msg, received
            return
        if not all(math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-4)
                   for a, b in zip(self.depth_info.k, self.info.k)):
            self.close()
            return
        # The registered camera profile projects depth onto the colour plane.
        # Keep the original frame ID, stamp and colour intrinsics.
        d = RegisteredDepth(self.instance, received, _stamp_ns(msg), msg.header.frame_id,
                            self.info.header.frame_id, msg.width, msg.height, self.identity, True)
        if not self.worker.receive_depth(msg, self.info, d):
            self.close()

    def on_depth(self, msg):
        if self.mode != "async-rgbd":
            return
        if not self._recent(msg) or msg.encoding not in ("16UC1", "mono16", "32FC1"):
            self.close()
            return
        if self.sources != {}:
            self._pair_depth(msg, self.clock())

    def on_image(self, msg):
        now = self.clock()
        if self.worker is None:
            return
        stamp = _stamp_ns(msg)
        if stamp and stamp <= self.last_stamp:
            return
        if (not self._recent(msg)
                or now - self.info_received > MAX_AGE_NS or not self._recent(self.info)
                or msg.encoding not in ("rgb8", "bgr8") or msg.step != msg.width * 3
                or len(msg.data) != msg.height * msg.step):
            self.close()
            return
        self.last_stamp = stamp
        self.seq += 1
        self.worker.submit(msg, ColorFrame(self.instance, self.seq, now, stamp, self.frame,
                                           msg.width, msg.height, self.identity))

    def poll(self):
        if self.worker is None:
            return
        result = self.worker.poll()
        if self.worker.stats().get("failed") or self.clock() - self.info_received > MAX_AGE_NS:
            self.close()
            return
        if result is None:
            return
        age = self.wall() - result.frame.image_stamp_ns
        if (not -20_000_000 <= age <= MAX_AGE_NS or
                (result.evidence and self.wall() - result.evidence.stamp_ns > MAX_AGE_NS)):
            self.close()
            return
        if not self.worker.valves()["header"]["valid"]:
            return
        self.node.detection_pub.publish(result.detection_msg)
        self.node.json_pub.publish(result.json_msg)
        self.node.annotated_pub.publish(result.annotated_msg)
        if not self.ready_logged:
            self.node.get_logger().info("Async camera published " + self.mode)
            self.ready_logged = True
        if result.evidence and not self.depth_logged:
            self.node.get_logger().info("Async camera paired registered depth")
            self.depth_logged = True

    def query(self, request, response):
        if (self.mode == "async-rgbd" and self.worker is not None
                and self._recent(self.info) and 0 <= self.wall() - self.last_stamp <= MAX_AGE_NS):
            return self.worker.trigger()
        response.success = False
        response.message = '{"error":"no_registered_depth","window_s":3.0}'
        return response
