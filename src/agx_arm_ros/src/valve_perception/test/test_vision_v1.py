"""Offline contract, provenance, window and Web cache integration tests."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "agx_studio_web"))
from agx_studio_web.state_v1 import StateAdapter
from valve_perception.vision_v1 import (
    ColorFrame, RegisteredDepth, VisionAdapter, STABLE_XYZ, VALVES, UNKNOWN_AGE,
)

COLOR = "color_optical_frame"
ROS = 1_800_000_000_000_000_000


def payload(x=100, score=0.8, z=1.0):
    xyz = dict(x=0.1, y=-0.2, z=z, pixel_x=x + 40, pixel_y=80, frame_id=COLOR)
    return [dict(class_id="valve", x=x, y=40, width=80, height=80,
                 score=score, center_xyz_m=xyz)]


class VisionTest(unittest.TestCase):
    def setUp(self):
        self.now = 10_000_000_000
        self.seq = 0
        self.web = StateAdapter(lambda: self.now)
        self.vision = VisionAdapter(instance="boot.1", camera_frame=COLOR,
                                    calibration_id="cal.1", clock=lambda: self.now,
                                    publish=self.web.publish)

    def pair(self, step=100_000_000):
        self.now += step
        self.seq += 1
        stamp = ROS + self.now
        frame = ColorFrame(self.vision.instance, self.seq, self.now, stamp,
                           COLOR, 640, 480, "cal.1")
        depth = RegisteredDepth(frame.instance, self.now - 5_000_000, stamp - 1_000_000,
                                COLOR, COLOR, 640, 480, "cal.1", True)
        return frame, depth

    def feed(self, count=1, step=100_000_000, **kwargs):
        for _ in range(count):
            frame, depth = self.pair(step)
            self.assertTrue(self.vision.observe(frame, payload(**kwargs), depth))
        return self.vision.stable_xyz("q")

    def read(self):
        status, body = self.web.http("GET", "/api/v1/state?modules=vision")
        self.assertEqual(status, 200)
        item, = body["items"]
        return item

    def invalid(self, reason=None):
        result = self.vision.stable_xyz("q")
        self.assertFalse(result["header"]["valid"])
        self.assertEqual(result["xyz_m"], [0, 0, 0])
        self.assertEqual(result["samples"], 0)
        self.assertTrue(result["reason"])
        if reason:
            self.assertEqual(result["reason"], reason)

    def test_contract_and_web_projection(self):
        spec = json.loads((HERE.parents[5] / "docs/interfaces.v1.json").read_text())
        entries = {e["path"]: e for e in spec["interfaces"]}
        self.assertEqual(entries[VALVES]["kind"], "topic")
        self.assertEqual(entries[STABLE_XYZ]["kind"], "service")
        self.assertEqual(entries[STABLE_XYZ]["policy"], "bounded")
        sub = self.web.subscribe("/ws/v1/state", dict(type="subscribe", modules=["vision"]))
        result = self.feed(10)
        self.assertEqual(set(result), {"header", "frame_id", "reason", "samples", "xyz_m"})
        self.assertEqual(result["frame_id"], COLOR)
        self.assertEqual(result["samples"], 10)
        self.assertEqual(result["xyz_m"], [0.1, -0.2, 1.0])
        self.assertEqual(result["reason"], "")
        item = self.read()
        self.assertEqual(sub.pull()["items"], [item])
        self.assertEqual(item["path"], spec["namespace"] + "/" + VALVES)
        self.assertEqual(item["header"], dict(source="Vision", instance="boot.1", seq="10",
                         observed_ns=str(self.now - 5_000_000), valid=True, age_ms=5))
        self.assertEqual(item["data"], dict(camera_frame=COLOR, image_stamp_ns=str(ROS + self.now),
                         detections=[dict(bbox_xywh_px=[100, 40, 80, 80], score=0.8,
                                          has_depth=True, center_m=result["xyz_m"])]))
        self.assertFalse(self.vision.stable_xyz("../")["header"]["valid"])
        self.vision.valves()["data"]["detections"].clear()
        self.assertEqual(self.read(), item)
        self.assertEqual(sub.pull()["items"], [])

    def test_rank_span_and_window(self):
        self.feed(8, z=4.0)
        self.feed(1, score=0.95, z=1.0)
        self.invalid("insufficient_valid_xyz_samples")
        result = self.feed(score=0.96, z=2.0, x=125)
        self.assertEqual(result["xyz_m"][2], 1.5)
        self.feed(x=126, score=0.7)
        self.invalid("target_moved_during_3s_window")
        self.feed(10, step=400_000_000)
        self.invalid("insufficient_valid_xyz_samples")
        self.assertTrue(self.feed(10)["header"]["valid"])

    def test_missing_depth_and_empty_frame(self):
        self.feed(9)
        frame, _ = self.pair()
        self.vision.observe(frame, payload())
        self.invalid("missing_depth")
        self.assertFalse(self.read()["data"]["detections"][0]["has_depth"])
        self.assertEqual(self.feed()["samples"], 10)
        frame, depth = self.pair()
        self.vision.observe(frame, [], depth)
        self.assertTrue(self.read()["header"]["valid"])
        self.assertEqual(self.read()["data"]["detections"], [])
        self.invalid()
        for _ in range(5):
            frame, depth = self.pair()
            self.vision.observe(frame, [dict(payload()[0], center_xyz_m=None)], depth)
            self.invalid()
        self.feed()
        self.invalid("insufficient_valid_xyz_samples")

    def test_reject_bad_depth_preserve_box(self):
        self.feed(10)
        for fields in (dict(frame_id="depth"), dict(info_frame_id="depth"), dict(width=639),
                       dict(aligned_to_color=False), dict(instance="other"),
                       dict(calibration_id="cal.2"), dict(received_ns=None),
                       dict(received_ns=ROS), dict(received_ns=1), dict(stamp_ns=0),
                       dict(stamp_ns=ROS + 999_000_000_000)):
            with self.subTest(fields=fields):
                frame, depth = self.pair()
                self.vision.observe(frame, payload(), replace(depth, **fields))
                self.invalid()
                valve, = self.read()["data"]["detections"]
                self.assertFalse(valve["has_depth"])
                self.assertEqual(valve["center_m"], [0, 0, 0])
        self.feed()
        self.invalid("insufficient_valid_xyz_samples")

    def test_source_time_restart_and_silence(self):
        self.feed(10)
        self.now += 495_000_000
        self.assertTrue(self.vision.stable_xyz("q")["header"]["valid"])
        self.now += 1
        self.vision.tick()
        self.assertFalse(self.read()["header"]["valid"])
        self.assertEqual(self.read()["data"]["detections"], [])
        self.invalid("latest_xyz_is_stale")
        self.feed()
        self.invalid("insufficient_valid_xyz_samples")
        self.feed(9)
        self.vision.disconnect()
        self.invalid("disconnected")
        frame, depth = self.pair()
        self.assertFalse(self.vision.observe(frame, payload(), depth))
        self.vision.restart("boot.2")
        self.assertFalse(self.read()["header"]["valid"])
        self.assertFalse(self.vision.observe(frame, payload(), depth))
        with self.assertRaises(ValueError):
            self.vision.restart("boot.1")
        self.seq = 0
        self.feed()
        self.invalid("insufficient_valid_xyz_samples")
        self.assertEqual(self.read()["header"]["instance"], "boot.2")

    def test_unknown_or_invalid_color_metadata(self):
        self.feed(10)
        self.vision.observe(None, payload())
        self.invalid()
        for fields in (dict(received_ns=None), dict(received_ns=0), dict(received_ns=ROS),
                       dict(received_ns=1), dict(image_stamp_ns=0), dict(image_stamp_ns=None),
                       dict(frame_id="depth"), dict(calibration_id="cal.2")):
            frame, depth = self.pair()
            self.assertFalse(self.vision.observe(replace(frame, **fields), payload(), depth))
            self.invalid()
            self.assertFalse(self.read()["header"]["valid"])
            if fields.get("received_ns", 1) in (None, 0, ROS):
                self.assertEqual(self.read()["header"]["age_ms"], UNKNOWN_AGE)

    def test_replay_and_clock_rollback(self):
        frame, depth = self.pair()
        self.vision.observe(frame, payload(), depth)
        self.now += 50_000_000
        self.assertFalse(self.vision.observe(frame, payload(), depth))
        self.assertEqual(self.read()["header"]["age_ms"], 55)
        second, _ = self.pair()
        self.vision.observe(second, payload(), depth)
        self.invalid()
        third, d = self.pair()
        self.assertFalse(self.vision.observe(replace(third, image_stamp_ns=frame.image_stamp_ns),
                                             payload(), d))
        self.feed(10)
        self.now -= 1_000_000_000
        self.invalid()
        self.assertFalse(self.read()["header"]["valid"])

    def test_malformed_legacy_values(self):
        for changes in (dict(z=0), dict(x=float("nan")), dict(y=10**400),
                        dict(pixel_y=81), dict(frame_id="depth")):
            frame, depth = self.pair()
            data = payload()
            data[0]["center_xyz_m"].update(changes)
            self.vision.observe(frame, data, depth)
            self.invalid()
            self.assertFalse(self.read()["data"]["detections"][0]["has_depth"])
        for data in (payload(score=float("inf")), payload(x=-1), payload() * 2, [{}]):
            frame, depth = self.pair()
            self.assertFalse(self.vision.observe(frame, data, depth))
            self.invalid()

    def test_new_source_requires_explicit_restart(self):
        self.feed(10)
        frame, depth = self.pair()
        self.assertFalse(self.vision.observe(replace(frame, instance="boot.2"), payload(), depth))
        self.invalid("disconnected")
        self.assertFalse(self.read()["header"]["valid"])
        self.assertFalse(self.vision.observe(frame, payload(), depth))
        self.vision.restart("boot.2")
        self.assertTrue(self.feed(10)["header"]["valid"])
        self.assertFalse(self.vision.observe(frame, payload(), depth))
        self.assertTrue(self.vision.stable_xyz("q")["header"]["valid"])

    def test_pairing_limit_and_duplicate_depth_stamp(self):
        frame, depth = self.pair()
        self.vision.observe(frame, payload(), replace(depth, stamp_ns=frame.image_stamp_ns - 120_000_000))
        self.assertTrue(self.read()["data"]["detections"][0]["has_depth"])
        frame, depth = self.pair()
        self.vision.observe(frame, payload(), replace(depth, stamp_ns=frame.image_stamp_ns - 120_000_001))
        self.invalid("unpaired_depth")
        frame, depth = self.pair()
        self.vision.observe(frame, payload(), depth)
        next_frame, fresh = self.pair()
        self.vision.observe(next_frame, payload(), replace(fresh, stamp_ns=depth.stamp_ns))
        self.invalid("unpaired_depth")
