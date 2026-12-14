"""Opt-in host adapter. No ROS initialization, subscriptions or device access.

Use one owner/event-loop thread for every public call. Feed trusted metadata
and the original messages at ingress. Pump poll() regularly, including on idle,
and consume its return immediately on that loop. Only the owner publishes.
A cancellation retires the stream. restart() needs a new producer instance.
close(wait=False) invalidates immediately. Join with close() before unloading.
"""
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import threading
import time
from types import MethodType, SimpleNamespace

from cv_bridge import CvBridge, CvBridgeError
from std_srvs.srv import Trigger

from agx_studio_common.frame_budget import FrameBudget
from .detector import ValveTracker
from .valve_detector_node import ValveDetectorNode as Node
from .vision_v1 import (ColorFrame, RegisteredDepth, VisionAdapter, PAIR_NS,
                        _fresh, _stamp, _uint)
from .xyz_window import TopScoreXYZWindow


@dataclass(frozen=True)
class _Job:
    frame: ColorFrame
    image: object
    depth: object
    info: object
    evidence: RegisteredDepth
    observed_ns: int


@dataclass(frozen=True)
class Output:
    frame: ColorFrame
    evidence: RegisteredDepth
    json_msg: object
    detection_msg: object
    annotated_msg: object


class _Sink:
    def publish(self, msg):
        self.msg = msg


def _stamp_ns(msg):
    stamp = msg.header.stamp
    if not _uint(stamp.sec, 31) or not 0 <= stamp.nanosec < 10**9:
        return 0
    return stamp.sec * 10**9 + stamp.nanosec


def run_callback(job, tracker):
    """Run the unchanged image callback on private state. No live publishers."""
    # Budget was charged at ingress. Use source time for ROI continuity too.
    tracked = SimpleNamespace(update=lambda image: tracker.update(
        image, now=job.frame.received_ns / 1e9))
    obj = SimpleNamespace(
        _frame_budget=SimpleNamespace(admit=lambda *_: True), tracker=tracked,
        bridge=CvBridge(), depth_frames=[job.depth] if job.depth is not None else [],
        camera_info=job.info, depth_sample_radius=25, xyz_window=TopScoreXYZWindow(),
        publish_annotated=True, annotated_pub=_Sink(), json_pub=_Sink(), detection_pub=_Sink(),
        _to_json=Node._to_json, _to_ros_detection=Node._to_ros_detection)
    obj._nearest_depth = MethodType(Node._nearest_depth, obj)
    obj._center_xyz = MethodType(Node._center_xyz, obj)
    Node._image_callback(obj, job.image)
    return Output(job.frame, job.evidence, obj.json_pub.msg,
                  obj.detection_pub.msg, obj.annotated_pub.msg)


class AsyncVision:
    """Explicit opt-in. Keep the existing synchronous callback when disabled.

    publish is the optional, synchronous StateAdapter.publish sink, never a
    robot command. The callback runs in a single worker and must not publish.
    No future callbacks, executor backlog or worker access to shared windows.
    """

    def __init__(self, *, instance, camera_frame, calibration_id, enabled=False,
                 clock=time.monotonic_ns, publish=None, callback=run_callback):
        self._owner = threading.get_ident()
        self._clock, self._callback = clock, callback
        self._vision = VisionAdapter(instance=instance, camera_frame=camera_frame,
                                     calibration_id=calibration_id, clock=clock, publish=publish)
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="vision") if enabled is True else None
        self._active = self._pending = None
        self._counts = Counter()
        self._closed = False
        self._retired = set()
        self._init_stream()

    def _init_stream(self):
        self._online = self._pool is not None
        self._budget = FrameBudget(15)
        self._tracker = ValveTracker(35, 160, 0.65)
        self._depths = deque(maxlen=12)
        self._last_seq = -1
        self._received = self._stamp = 0
        self._depth_received = self._depth_stamp = 0

    def _check(self):
        if threading.get_ident() != self._owner:
            raise RuntimeError("use the owner event loop")

    def stats(self):
        self._check()
        return dict(self._counts, active=int(self._active is not None),
                    pending=int(self._pending is not None), depths=len(self._depths))

    def receive_depth(self, msg, info, evidence):
        """Snapshot depth and CameraInfo together. Never relabel a depth frame."""
        self._check()
        if not self._online:
            return False
        if isinstance(evidence, RegisteredDepth) and evidence.instance != self._vision.instance:
            return False
        if not self._valid_depth(msg, info, evidence):
            self._depths.clear()
            self._counts["invalid_depth"] += 1
            return False
        # CvBridge can return a view over the ROS message. Own its backing bytes.
        obj = SimpleNamespace(bridge=CvBridge(), depth_frames=deque(), camera_info=None)
        try:
            Node._depth_callback(obj, deepcopy(msg))
            Node._camera_info_callback(obj, deepcopy(info))
        except (CvBridgeError, AttributeError, ValueError, TypeError, BufferError):
            self._depths.clear()
            self._counts["invalid_depth"] += 1
            return False
        self._depths.append((obj.depth_frames[0], obj.camera_info, evidence))
        return True

    def _valid_depth(self, msg, info, d):
        if not isinstance(d, RegisteredDepth) or msg is None or info is None:
            return False
        return (d.aligned_to_color is True and d.calibration_id == self._vision.calibration_id
                and d.frame_id == msg.header.frame_id == self._vision.camera_frame
                and d.info_frame_id == info.header.frame_id == d.frame_id
                and (msg.width, msg.height) == (d.width, d.height) == (info.width, info.height)
                and msg.encoding in ("16UC1", "mono16", "32FC1")
                and msg.step == msg.width * (4 if msg.encoding == "32FC1" else 2)
                and len(msg.data) == msg.step * msg.height
                and _fresh(d.received_ns, self._clock()) and _stamp(d.stamp_ns)
                and _stamp_ns(msg) == d.stamp_ns and all(math.isfinite(x) for x in info.k)
                and info.k[0] > 0 and info.k[4] > 0)

    def _snapshot(self, frame, image):
        pair = min(self._depths, default=None,
                   key=lambda item: abs(item[2].stamp_ns - frame.image_stamp_ns))
        if pair:
            record, info, d = pair
            if (abs(d.stamp_ns - frame.image_stamp_ns) <= PAIR_NS
                    and (frame.width, frame.height) == (d.width, d.height)
                    and _fresh(d.received_ns, self._clock())):
                return _Job(frame, deepcopy(image), record, info, d,
                            min(frame.received_ns, d.received_ns))
        return _Job(frame, deepcopy(image), None, None, None, frame.received_ns)

    def submit(self, image, frame):
        """Return admission, not completion. At most one replaceable pending slot."""
        self._check()
        if not self._online:
            return False
        if not isinstance(frame, ColorFrame) or frame.instance != self._vision.instance:
            if (not isinstance(frame, ColorFrame) or not isinstance(frame.instance, str)
                    or frame.instance not in self._retired):
                self.disconnect()
            return False
        if not _uint(frame.seq) or frame.seq <= self._last_seq:
            self._counts["replay"] += 1
            return False
        self._last_seq = frame.seq
        if (image is None or frame.frame_id != image.header.frame_id
                or frame.frame_id != self._vision.camera_frame
                or frame.calibration_id != self._vision.calibration_id
                or (frame.width, frame.height) != (image.width, image.height)
                or not _stamp(frame.image_stamp_ns) or frame.image_stamp_ns != _stamp_ns(image)
                or frame.image_stamp_ns <= self._stamp or not _stamp(frame.received_ns)
                or frame.received_ns <= self._received):
            self._counts["invalid_frame"] += 1
            self.disconnect()
            return False
        self._received, self._stamp = frame.received_ns, frame.image_stamp_ns
        if not _fresh(frame.received_ns, self._clock()):
            self._counts["expired"] += 1
            return False
        if not self._budget.admit("color", frame.received_ns / 1e9):
            self._counts["throttled"] += 1
            return False
        job = self._snapshot(frame, image)
        self._counts["admitted"] += 1
        if self._active is None:
            self._start(job)
        else:
            if self._pending is not None:
                self._counts["overwritten"] += 1
            self._pending = job
        return True

    def _start(self, job):
        if not _fresh(job.observed_ns, self._clock()):
            self._counts["expired"] += 1
            return
        d = job.evidence
        if d and (d.stamp_ns <= self._depth_stamp or d.received_ns <= self._depth_received):
            # A depth sample cannot provide two independent XYZ observations.
            job = _Job(job.frame, job.image, None, None, None, job.frame.received_ns)
        tracker = deepcopy(self._tracker)
        self._active = (job, tracker, self._pool.submit(self._callback, job, tracker))
        self._counts["started"] += 1

    def _finish(self, job, tracker, future):
        if not self._online or job.frame.instance != self._vision.instance or future.cancelled():
            self._counts["discarded"] += 1
            return None
        if future.exception() is not None:
            self._counts["failed"] += 1
            self.disconnect()
            return None
        output = future.result()
        if output.frame != job.frame or output.evidence != job.evidence:
            self.disconnect()
            return None
        data = json.loads(output.json_msg.data)
        if not _fresh(job.observed_ns, self._clock()):
            self._counts["expired"] += 1
            return None
        if not self._vision.observe(job.frame, data, job.evidence):
            self._counts["discarded"] += 1
            return None
        if (not self._online or self._vision.instance != job.frame.instance
                or not _fresh(job.observed_ns, self._clock())):
            self._vision.tick()
            self._counts["discarded"] += 1
            return None
        if job.evidence:
            self._depth_stamp = job.evidence.stamp_ns
            self._depth_received = job.evidence.received_ns
        self._tracker = tracker
        self._counts["completed"] += 1
        return output

    def poll(self):
        """Called on the host loop. Never wait for a running detector."""
        self._check()
        now = self._vision.tick()
        if self._pending and not _fresh(self._pending.observed_ns, now):
            self._counts["expired"] += 1
            self._pending = None
        if self._active is None or not self._active[2].done():
            return None
        active, self._active = self._active, None
        result = self._finish(*active)
        if self._pending is not None:
            job, self._pending = self._pending, None
            self._start(job)
        return result

    def valves(self):
        self._check()
        return self._vision.valves()

    def stable_xyz(self, request_id):
        self._check()
        return self._vision.stable_xyz(request_id)

    def trigger(self):
        self._check()
        window = SimpleNamespace(query=self._vision.query_window)
        return Node._get_xyz_3s(SimpleNamespace(xyz_window=window), None, Trigger.Response())

    def disconnect(self):
        self._check()
        if not self._online:
            return
        self._online = False
        self._retired.add(self._vision.instance)
        self._depths.clear()
        self._counts["cancelled"] += int(self._pending is not None)
        self._pending = None
        if self._active:
            self._active[2].cancel()
        self._vision.disconnect()

    def cancel(self):
        """Cancel all publication rights, even if native work cannot be preempted."""
        self.disconnect()

    def restart(self, instance):
        self._check()
        if self._closed or self._pool is None:
            raise RuntimeError("closed or disabled")
        self.disconnect()
        self._vision.restart(instance)
        self._init_stream()

    def close(self, wait=True):
        self._check()
        self.disconnect()
        self._closed = True
        if self._pool:
            self._pool.shutdown(wait=wait, cancel_futures=True)
        self._active = None
