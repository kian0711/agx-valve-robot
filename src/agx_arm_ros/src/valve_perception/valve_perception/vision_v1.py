"""Offline Vision v1 projection. No ROS nodes, control calls or Web imports.

Use one adapter per trusted colour stream on the StateAdapter event loop.
Pass state.publish as publish, feed decoded legacy detections and metadata
from the SAME callback, and call tick() before display reads / on idle.
A bare detections_json message cannot establish frame or timing provenance.
On disconnect call disconnect(), then restart() with a new source instance.
ROS stamps are only for pairing and ordering. All received_ns values must
come from the first trusted Jetson ingress in the current boot.
"""
from copy import deepcopy
from dataclasses import dataclass
import re
import sys
import time

from .xyz_window import TopScoreXYZWindow

VALVES = "vision/valves"
STABLE_XYZ = "vision/stable_xyz"
UNKNOWN_AGE = 2**32 - 1
PAIR_NS = 120_000_000
MAX_AGE_NS = 500_000_000
_ID = re.compile(r"[A-Za-z0-9_.-]{1,100}")


@dataclass(frozen=True)
class ColorFrame:
    instance: str
    seq: int
    received_ns: int
    image_stamp_ns: int
    frame_id: str
    width: int
    height: int
    calibration_id: str


@dataclass(frozen=True)
class RegisteredDepth:
    """Evidence from the paired depth and CameraInfo, never inferred from RGB."""
    instance: str
    received_ns: int
    stamp_ns: int
    frame_id: str
    info_frame_id: str
    width: int
    height: int
    calibration_id: str
    aligned_to_color: bool


def _id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _uint(value, bits=64):
    return type(value) is int and 0 <= value < 2**bits


def _stamp(value):
    return _uint(value) and value > 0


def _number(value):
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _fresh(stamp, now):
    return _stamp(stamp) and _stamp(now) and 0 <= now - stamp <= MAX_AGE_NS


def _box(item, frame):
    if not isinstance(item, dict) or item.get("class_id") != "valve":
        return None
    box = [item.get(k) for k in ("x", "y", "width", "height")]
    score = item.get("score")
    if not all(_uint(v, 31) for v in box) or not _number(score) or not 0 <= score <= 1:
        return None
    x, y, w, h = box
    if not w or not h or x + w > frame.width or y + h > frame.height:
        return None
    return dict(bbox_xywh_px=box, score=float(score), has_depth=False, center_m=[0.0] * 3)


class VisionAdapter:
    """The caller pins the calibrated colour optical frame and calibration ID.

    Output sequence numbers count publications, including invalidations.
    Input seq and ROS stamp guard against replay. image_stamp_ns identifies
    the source image, including when Web serializes uint64 values as strings.
    """

    def __init__(self, *, instance, camera_frame, calibration_id, publish=None,
                 clock=time.monotonic_ns, source="Vision"):
        if not all(_id(v) for v in (instance, source, calibration_id, camera_frame)):
            raise ValueError("invalid source or calibration identity")
        self.clock, self.publish = clock, publish
        self.source, self.camera_frame = source, camera_frame
        self.calibration_id = calibration_id
        self._seen = {instance}
        self._begin(instance)

    def _begin(self, instance):
        self.instance = instance
        self._out_seq = 0
        self._input_seq = -1
        self._last_received = self._last_stamp = 0
        self._depth_stamp = self._depth_received = self._last_xyz = 0
        self._connected = True
        self._window = TopScoreXYZWindow()
        self._reason = "no_valid_xyz_in_last_3s"
        self._observed = 0
        self._valid = False
        self._data = dict(camera_frame=self.camera_frame, image_stamp_ns=0, detections=[])

    def _header(self, now, valid):
        known = _stamp(now) and 0 < self._observed <= now
        age = (now - self._observed) // 1_000_000 if known else UNKNOWN_AGE
        return dict(source=self.source, instance=self.instance, seq=self._out_seq,
                    observed_ns=self._observed, valid=valid and _fresh(self._observed, now),
                    age_ms=min(age, UNKNOWN_AGE))

    def _emit(self, now):
        self._out_seq += 1
        if self.publish is not None:
            self.publish(VALVES, self._header(now, self._valid), deepcopy(self._data))

    def _invalidate(self, reason, now):
        self._window = TopScoreXYZWindow()
        self._valid = False
        self._reason = reason
        self._data["detections"] = []
        self._emit(now)

    def disconnect(self):
        self._connected = False
        self._invalidate("disconnected", self.clock())

    def restart(self, instance):
        if not _id(instance) or instance in self._seen:
            raise ValueError("new instance required")
        self._seen.add(instance)
        self._begin(instance)
        self._emit(self.clock())

    def tick(self):
        """Expire a silent stream in Web without refreshing its observation."""
        now = self.clock()
        if self._valid and (not _fresh(self._observed, now) or now < self._last_received):
            self._invalidate("latest_xyz_is_stale", now)
        return now

    def valves(self):
        now = self.tick()
        return dict(header=self._header(now, self._valid), data=deepcopy(self._data))

    def _depth_error(self, frame, depth, xyz, box, now):
        if not isinstance(depth, RegisteredDepth) or not isinstance(xyz, dict):
            return "missing_depth"
        if (depth.instance != self.instance or depth.aligned_to_color is not True
                or depth.frame_id != self.camera_frame or depth.info_frame_id != self.camera_frame
                or xyz.get("frame_id") != self.camera_frame
                or not _uint(depth.width, 31) or not _uint(depth.height, 31)
                or (depth.width, depth.height) != (frame.width, frame.height)):
            return "unaligned_depth"
        if depth.calibration_id != self.calibration_id:
            return "calibration_mismatch"
        if not _fresh(depth.received_ns, now) or depth.received_ns <= self._depth_received:
            return "invalid_depth_time"
        if (not _stamp(depth.stamp_ns) or depth.stamp_ns <= self._depth_stamp
                or abs(depth.stamp_ns - frame.image_stamp_ns) > PAIR_NS):
            return "unpaired_depth"
        x, y, w, h = box
        if (not all(_number(xyz.get(k)) for k in ("x", "y", "z")) or xyz["z"] <= 0
                or not all(_uint(xyz.get(k), 31) for k in ("pixel_x", "pixel_y"))
                or xyz["pixel_x"] >= frame.width or xyz["pixel_y"] >= frame.height
                or (xyz["pixel_x"], xyz["pixel_y"]) != (round(x + w / 2), round(y + h / 2))):
            return "invalid_xyz"
        return ""

    def observe(self, frame, detections, depth=None):
        """Consume one source frame. A rejected replay cannot refresh the cache."""
        now = self.tick()
        if not self._connected:
            return False
        if not isinstance(frame, ColorFrame):
            self._observed = 0
            self._invalidate("missing_metadata", now)
            return False
        if frame.instance != self.instance:
            # Unexpected source change: retire this stream until the host
            # explicitly identifies the new producer. Ignore retired traffic.
            if not _id(frame.instance) or frame.instance not in self._seen:
                self.disconnect()
            return False
        if not _uint(frame.seq) or frame.seq <= self._input_seq:
            return False
        self._input_seq = frame.seq
        self._observed = frame.received_ns if _stamp(frame.received_ns) else 0
        stamp = frame.image_stamp_ns if _stamp(frame.image_stamp_ns) else 0
        self._data = dict(camera_frame=self.camera_frame, image_stamp_ns=stamp, detections=[])
        if (not _fresh(self._observed, now) or self._observed <= self._last_received
                or stamp <= self._last_stamp):
            self._invalidate("invalid_frame_time", now)
            return False
        self._last_received, self._last_stamp = self._observed, stamp
        if frame.frame_id != self.camera_frame or frame.calibration_id != self.calibration_id:
            self._invalidate("frame_or_calibration_mismatch", now)
            return False
        if (not _uint(frame.width, 31) or not frame.width or not _uint(frame.height, 31)
                or not frame.height or not isinstance(detections, list) or len(detections) > 1):
            self._invalidate("invalid_frame", now)
            return False
        self._valid = True
        self._reason = "no_valid_xyz_in_last_3s"
        if detections:
            item = detections[0]
            valve = _box(item, frame)
            if valve is None:
                self._invalidate("invalid_detection", now)
                return False
            self._data["detections"].append(valve)
            xyz = item.get("center_xyz_m")
            self._reason = self._depth_error(frame, depth, xyz, valve["bbox_xywh_px"], now)
            if not self._reason:
                self._observed = min(self._observed, depth.received_ns)
                if self._observed - self._last_xyz > MAX_AGE_NS:
                    self._window = TopScoreXYZWindow()
                self._last_xyz = self._observed
                self._depth_stamp, self._depth_received = depth.stamp_ns, depth.received_ns
                valve.update(has_depth=True, center_m=[float(xyz[k]) for k in ("x", "y", "z")])
                self._window.add(valve["score"], xyz, now=self._observed / 1e9)
        # A brief miss contributes no sample and disables the current answer.
        # Never mix samples across a registration or timing failure.
        if self._reason not in ("", "missing_depth", "no_valid_xyz_in_last_3s"):
            self._window = TopScoreXYZWindow()
        self._emit(now)
        return True

    def _query(self, request_id):
        now = self.tick()
        reason = self._reason if _id(request_id) else "invalid_request_id"
        result = None
        if not reason:
            try:
                result, reason = self._window.query(now=now / 1e9)
            except OverflowError:
                reason = "invalid_xyz"
            if result and not all(_number(result[k]) for k in ("x", "y", "z")):
                result, reason = None, "invalid_xyz"
        return now, result, reason

    def query_window(self):
        """Legacy Trigger view of the same validated window, including diagnostics."""
        _, result, reason = self._query("trigger")
        return result, reason

    def stable_xyz(self, request_id):
        """Bounded read. Never perform a TF transform or a controller action."""
        now, result, reason = self._query(request_id)
        return dict(header=self._header(now, result is not None),
                    frame_id=self.camera_frame, reason=reason or "",
                    xyz_m=[result[k] for k in ("x", "y", "z")] if result else [0.0] * 3,
                    samples=result["valid_samples"] if result else 0)
