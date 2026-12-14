"""Jetson offline three-way replay. Run from the project root under the entry lock.

Source ROS Humble, add valve_perception and agx_studio_common source packages
to PYTHONPATH, build the optional extension in scratch, and pass its build-lib
directory as argv[1]. Requires the Jetson baseline object. No ROS initialization.
Only two static colour JPEGs are real. Depth, calibration and time are synthetic.
Clock controls admission and tracking only. Timers use real CPU and elapsed time.
"""
from collections import deque
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time
from types import MethodType, ModuleType, SimpleNamespace
from unittest.mock import patch

import cv2
from cv_bridge import CvBridge
import numpy as np
from sensor_msgs.msg import CameraInfo
from std_srvs.srv import Trigger

from agx_studio_common.frame_budget import FrameBudget
import valve_perception
from valve_perception.vision_v1 import ColorFrame, RegisteredDepth, VisionAdapter

ROOT = Path(__file__).resolve().parents[5]
PKG = Path(__file__).resolve().parents[1]
SOURCE = PKG / "valve_perception"
BASE = "788fc955de66f39271ac9b0b4f94d54e2dc43aa1"  # 35acd6c^
OLD = "678022fdd7096706aabf224b5a002e345bdc06aa57adb715d681113322f4a668"
NEW = "33b3582bde0cad38e9a64699b66d55fab61da1d4ad3f727006cdc2d1c65783f4"
COLOR = "fixture_color_optical_frame"
HZ = 15


def load_source(name, raw, digest):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("unexpected source: " + name)
    mod = ModuleType(name)
    sys.modules[name] = mod
    exec(compile(raw, name, "exec"), vars(mod))
    return mod


def variants(lib):
    valve_perception.__path__.insert(0, str(lib / "valve_perception"))
    from valve_perception import detector, valve_detector_node, xyz_window
    assert Path(detector.__file__).resolve() == SOURCE / "detector.py"
    assert detector._vote_levels is not None and cv2.__version__ == "4.5.4"
    assert cv2.getNumThreads() == 1
    for module in (valve_detector_node, xyz_window):
        path = Path(module.__file__).resolve()
        assert path.parent == SOURCE
        assert path.read_bytes() == historical(path)
    assert hashlib.sha256((SOURCE / "_hough_levels.cpp").read_bytes()).hexdigest() == (
        "05e513da4c91f322563987fb5b189bcece03d530b393003b7adc0f4dcdc7d834")
    path = SOURCE / "detector.py"
    baseline = load_source("installed_reference", historical(path), OLD)
    # Keep the original comparison pinned after detector.py evolves.
    raw = historical(path, "f5e44d4378c1b4764caf8989db78dc634c257c90")
    native = load_source("phase4_native", raw, NEW)
    native._vote_levels = detector._vote_levels
    fallback = load_source("python_fallback", raw, NEW)
    assert fallback._vote_levels is None
    print("baseline", OLD, "f5e44d4", NEW, "OpenCV", cv2.__version__)
    return valve_detector_node.ValveDetectorNode, (baseline, native, fallback)


def historical(path, revision=BASE):
    return subprocess.check_output(["git", "show", revision + ":" + str(path.relative_to(ROOT))],
                                   cwd=ROOT)


class Sink:
    def publish(self, value):
        self.msg = value


def offline(node, module):
    from valve_perception.xyz_window import TopScoreXYZWindow
    obj = SimpleNamespace(
        _frame_budget=FrameBudget(HZ), bridge=CvBridge(), tracker=module.ValveTracker(35, 160, 0.65),
        depth_frames=deque(maxlen=12), camera_info=None, depth_sample_radius=25,
        xyz_window=TopScoreXYZWindow(), _to_json=node._to_json,
        _to_ros_detection=node._to_ros_detection, detection_pub=Sink(), json_pub=Sink(),
        publish_annotated=True, annotated_pub=Sink())
    obj._nearest_depth = MethodType(node._nearest_depth, obj)
    obj._center_xyz = MethodType(node._center_xyz, obj)
    return obj


def messages(frame):
    h, w = frame.shape[:2]
    info = CameraInfo(width=w, height=h)
    info.k = [600., 0., w / 2, 0., 600., h / 2, 0., 0., 1.]
    bridge = CvBridge()
    rgb = bridge.cv2_to_imgmsg(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), "rgb8")
    mm = np.fromfunction(lambda y, x: 900 + x // 4 + y // 8, (h, w), dtype=int)
    depth = bridge.cv2_to_imgmsg(mm.astype(np.uint16), "16UC1")
    for msg in (info, depth, rgb):
        msg.header.frame_id = COLOR
    return info, depth, rgb


def check_projection(adapter, seq, received, rgb, depth, data, ok, response):
    # Simultaneous trusted ingress. ROS clock deliberately has a different epoch.
    stamp = rgb.header.stamp.sec * 10**9 + rgb.header.stamp.nanosec
    depth_stamp = depth.header.stamp.sec * 10**9 + depth.header.stamp.nanosec
    color = ColorFrame("trial", seq, received, stamp, COLOR, rgb.width, rgb.height, "synthetic")
    registration = RegisteredDepth("trial", received, depth_stamp, COLOR, COLOR,
                                   depth.width, depth.height, "synthetic", True)
    assert adapter.observe(color, data, registration)
    topic = adapter.valves()
    assert topic["header"]["valid"] and topic["header"]["observed_ns"] == received
    projected = topic["data"]["detections"]
    assert len(projected) == len(data)
    for item, valve in zip(data, projected):
        xyz = item["center_xyz_m"]
        assert valve["has_depth"] and valve["score"] == item["score"]
        assert valve["center_m"] == [xyz[k] for k in ("x", "y", "z")]
        assert valve["bbox_xywh_px"] == [item[k] for k in ("x", "y", "width", "height")]
    reply = adapter.stable_xyz("replay")
    legacy = json.loads(response)
    assert reply["header"]["valid"] == ok
    if ok:
        assert reply["frame_id"] == legacy["frame_id"]
        assert reply["xyz_m"] == [legacy[k] for k in ("x", "y", "z")]
        assert reply["samples"] == legacy["valid_samples"]
    else:
        assert reply["reason"] == legacy["error"]


def replay(node, modules, frame, count, trial, motor):
    info, depth, rgb = messages(frame)
    objects = [offline(node, mod) for mod in modules]
    times, centers, successes = [], [], 0
    adapter = VisionAdapter(instance="trial", camera_frame=COLOR, calibration_id="synthetic",
                            clock=lambda: received)
    for i in range(count):
        stamp = 100_000_000_000 + i * 66_666_667
        for msg, offset in ((info, 0), (depth, -33_000_000), (rgb, 0)):
            msg.header.stamp.sec, msg.header.stamp.nanosec = divmod(stamp + offset, 10**9)
        durations, outputs = [None] * 3, [None] * 3
        with patch("time.monotonic", new=lambda: stamp / 1e9):
            for j in range(3):
                index = (i + trial + j) % 3
                obj = objects[index]
                cpu, wall = time.process_time_ns(), time.perf_counter_ns()
                node._camera_info_callback(obj, info)
                node._depth_callback(obj, depth)
                node._image_callback(obj, rgb)
                reply = node._get_xyz_3s(obj, None, Trigger.Response())
                durations[index] = ((time.perf_counter_ns() - wall) / 1e6,
                                    (time.process_time_ns() - cpu) / 1e6)
                assert obj._frame_budget.accepted == i + 1
                outputs[index] = (obj.json_pub.msg.data, obj.detection_pub.msg,
                                  obj.annotated_pub.msg, reply.success, reply.message)
        assert outputs[0] == outputs[1] == outputs[2], (trial, i, motor)
        data, _, _, ok, response = outputs[0]
        detections = json.loads(data)
        received = stamp - 90_000_000_000
        check_projection(adapter, i, received, rgb, depth, detections, ok, response)
        assert len(detections) == (0 if motor else 1)
        assert ok == (not motor and i >= 9)
        if detections:
            xyz = detections[0]["center_xyz_m"]
            centers.append([xyz[k] for k in ("x", "y", "z")])
        successes += ok
        times.append(durations)
    return times, centers, successes


def summarize(times):
    for label, samples in zip(("baseline", "native", "fallback"), np.array(times).transpose(1, 0, 2)):
        wall, cpu = samples.T
        ranks = [math.ceil(len(wall) * p) - 1 for p in (0.50, 0.95, 0.99)]
        late = int((wall > 1000 / HZ).sum())
        print(f"{label} n={len(wall)} wall_ms={wall.mean():.3f} "
              f"p50/95/99={np.sort(wall)[ranks].round(3)} "
              f"cpu_ms={cpu.mean():.3f} cpu95={np.sort(cpu)[ranks[1]]:.3f} "
              f"late={late}/{len(wall)} ({late / len(wall):.1%})")


def main():
    if not __debug__:
        raise RuntimeError("requires assertions")
    cv2.setNumThreads(1)
    node, modules = variants(Path(sys.argv[1]).resolve())
    fixtures = PKG.parent / "valve_detector" / "test"
    a, b = [cv2.imread(str(fixtures / f"valve_scene_{key}.jpg"))
            for key in ("regression", "offset")]
    assert a.shape == b.shape == (480, 640, 3)
    scenes = [("normal", a, 30), ("offset", b, 30),
              ("motor_A", a[250:], 8), ("motor_B", b[220:], 8)]
    for name, frame, count in scenes:
        motor = name.startswith("motor")
        print(name, frame.shape, "warmup")
        with patch.object(modules[1], "_vote_levels", wraps=modules[1]._vote_levels) as votes:
            replay(node, modules, frame, 1, 0, motor)
            print(name, "native warmup calls", votes.call_count)
            if motor:
                assert votes.called
        all_times, coords, successes = [], [], 0
        for trial in range(3):
            times, centers, ok = replay(node, modules, frame, count, trial, motor)
            all_times.extend(times)
            coords.extend(centers)
            successes += ok
            print(name, "trial", trial + 1, "exact, mean wall_ms",
                  np.mean(times, axis=0)[:, 0].round(3))
        print(name, "all exact", "detections", len(coords), "Trigger success", successes,
              "xyz_span_m", np.ptp(coords, axis=0) if coords else None)
        summarize(all_times)


if __name__ == "__main__":
    main()
