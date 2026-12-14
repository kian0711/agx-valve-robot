"""Exercise the real ROS image callback without creating nodes or using devices."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

import cv2
from std_srvs.srv import Trigger

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / "agx_studio_common"))
from replay_vision import COLOR, PKG, messages, offline
from valve_perception import detector
from valve_perception.async_vision import AsyncVision, run_callback
from valve_perception.valve_detector_node import ValveDetectorNode as Node
from valve_perception.vision_v1 import ColorFrame, RegisteredDepth

SETTINGS = dict(instance="camera1", camera_frame=COLOR, calibration_id="fixture")
PERIOD = 66_666_667


def fixture(name="regression"):
    folder = PKG.parent / "valve_detector" / "test"
    return cv2.imread(str(folder / f"valve_scene_{name}.jpg"))


def pair(inputs, seq, received, instance="camera1"):
    info, depth, rgb = inputs
    stamp = 1_800_000_000_000_000_000 + seq * PERIOD
    for msg, delta in ((info, 0), (depth, -20_000_000), (rgb, 0)):
        msg.header.stamp.sec, msg.header.stamp.nanosec = divmod(stamp + delta, 10**9)
    frame = ColorFrame(instance, seq, received, stamp, COLOR, rgb.width, rgb.height, "fixture")
    evidence = RegisteredDepth(instance, received, stamp - 20_000_000, COLOR, COLOR,
                               depth.width, depth.height, "fixture", True)
    return frame, evidence


def drain(adapter):
    end = time.monotonic() + 10
    outputs = []
    while adapter.stats()["active"]:
        if time.monotonic() > end:
            raise TimeoutError("worker did not finish")
        result = adapter.poll()
        if result:
            outputs.append(result)
        else:
            time.sleep(0.001)
    return outputs


class AsyncTest(unittest.TestCase):
    def setUp(self):
        self.now = 10_000_000_000
        self.inputs = messages(fixture())
        self.sent = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = []

    def new(self, callback=run_callback, enabled=True):
        self.adapter = AsyncVision(**SETTINGS, clock=lambda: self.now, enabled=enabled,
                                   callback=callback, publish=lambda *args: self.sent.append(args))
        self.addCleanup(self.adapter.close)
        self.addCleanup(self.release.set)
        return self.adapter

    def block(self, job, tracker):
        self.calls.append((job.frame.instance, job.frame.seq, tracker._center))
        self.entered.set()
        if not self.release.wait(10):
            raise TimeoutError("gate")
        return run_callback(job, tracker)

    def send(self, i, instance="camera1"):
        self.now += PERIOD
        frame, d = pair(self.inputs, i, self.now, instance)
        info, depth, rgb = self.inputs
        self.assertTrue(self.adapter.receive_depth(depth, info, d))
        self.assertTrue(self.adapter.submit(rgb, frame))
        return frame

    def test_disabled_no_executor(self):
        a = self.new(enabled=False)
        f, d = pair(self.inputs, 1, self.now)
        self.assertFalse(a.submit(self.inputs[2], f))
        self.assertFalse(a.receive_depth(self.inputs[1], self.inputs[0], d))
        self.assertEqual(a.stats()["active"], 0)
        self.assertFalse(a.trigger().success)
        self.assertEqual(self.sent, [])

    def test_exact_admitted_images_and_trigger(self):
        a = self.new()
        reference = offline(Node, detector)
        info, depth, rgb = self.inputs
        # A deterministic blocked-consumer pattern, replacing every middle frame.
        for i in range(0, 18, 3):
            frames = [self.send(k) for k in range(i, i + 3)]
            first, second = drain(a)
            self.assertEqual((first.frame, second.frame), (frames[0], frames[2]))
            for result in (first, second):
                f = result.frame
                pair(self.inputs, f.seq, f.received_ns)
                with patch("time.monotonic", new=lambda: f.received_ns / 1e9):
                    Node._depth_callback(reference, depth)
                    Node._camera_info_callback(reference, info)
                    Node._image_callback(reference, rgb)
                self.assertEqual(result.json_msg, reference.json_pub.msg)
                self.assertEqual(result.detection_msg, reference.detection_pub.msg)
                self.assertEqual(result.annotated_msg, reference.annotated_pub.msg)
            with patch("time.monotonic", new=lambda: self.now / 1e9):
                expected = Node._get_xyz_3s(reference, None, Trigger.Response())
            self.assertEqual(a.trigger(), expected)
        self.assertTrue(a.trigger().success)
        self.assertEqual(a.stable_xyz("q")["samples"], 12)
        self.assertEqual(a.stats()["overwritten"], 6)
        self.now += 500_000_001
        self.assertFalse(a.trigger().success)
        self.assertFalse(a.valves()["header"]["valid"])
        self.assertFalse(self.sent[-1][1]["valid"])

    def test_blocked_ingress_snapshot_and_latest(self):
        a = self.new(self.block)
        first = self.send(1)
        self.assertTrue(self.entered.wait(2))
        original = self.inputs
        self.inputs = messages(fixture("offset"))
        for seq in range(2, 6):
            latest = self.send(seq)
            self.assertIsNone(a.poll())
            self.assertFalse(a.trigger().success)
            self.assertFalse(a.valves()["header"]["valid"])
        self.assertEqual(a.stats()["overwritten"], 3)
        self.assertEqual((a.stats()["active"], a.stats()["pending"], a.stats()["depths"]), (1, 1, 5))
        original[1].data[0:] = original[1].data[:0]
        original[2].header.frame_id = "wrong"
        self.release.set()
        one, two = drain(a)
        self.assertEqual((one.frame, two.frame), (first, latest))
        self.assertIsNotNone(json.loads(one.json_msg.data)[0]["center_xyz_m"])
        self.assertEqual(self.sent[0][1]["observed_ns"], first.received_ns)
        self.assertEqual(self.sent[0][1]["age_ms"], 266)
        self.assertEqual(self.sent[1][2]["image_stamp_ns"], latest.image_stamp_ns)

    def test_expired_running_pending_and_tracker_rollback(self):
        a = self.new(self.block)
        self.send(1)
        self.assertTrue(self.entered.wait(2))
        self.send(2)
        self.now += 500_000_001
        self.assertIsNone(a.poll())
        self.assertEqual(a.stats()["pending"], 0)
        self.release.set()
        self.assertEqual(drain(a), [])
        self.assertEqual(a.stats()["expired"], 2)
        self.assertEqual(self.sent, [])
        self.send(3)
        drain(a)
        self.assertIsNone(self.calls[-1][2])

    def test_cancel_reconnect_late_and_old_instance(self):
        a = self.new(self.block)
        old = self.send(1)
        self.assertTrue(self.entered.wait(2))
        self.send(2)
        a.cancel()
        self.assertEqual(a.stats()["cancelled"], 1)
        self.assertFalse(a.submit(self.inputs[2], old))
        with self.assertRaises(ValueError):
            a.restart("camera1")
        a.restart("camera2")
        new = self.send(1, "camera2")
        self.assertFalse(a.submit(self.inputs[2], old))
        self.release.set()
        out, = drain(a)
        self.assertEqual(out.frame, new)
        self.assertEqual(a.stats()["discarded"], 1)
        self.assertEqual([h["instance"] for _, h, _ in self.sent if h["valid"]], ["camera2"])
        self.assertIsNone(self.calls[-1][2])
        a.disconnect()
        self.assertFalse(a.valves()["header"]["valid"])
        self.assertFalse(a.trigger().success)

    def test_close_running_and_pending_never_publishes(self):
        a = self.new(self.block)
        self.send(1)
        self.assertTrue(self.entered.wait(2))
        self.send(2)
        a.close(wait=False)
        self.assertFalse(a.trigger().success)
        self.release.set()
        a.close()
        self.assertIsNone(a.poll())
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(any(h["valid"] for _, h, _ in self.sent))
        with self.assertRaises(RuntimeError):
            a.restart("camera2")

    def test_invalid_depth_and_unpaired_camera_info(self):
        a = self.new()
        info, depth, image = self.inputs
        for i, change in enumerate((dict(aligned_to_color=False), dict(calibration_id="wrong"),
                                    dict(stamp_ns=5), dict(received_ns=0),
                                    dict(info_frame_id="depth"), dict(frame_id="depth"))):
            self.now += PERIOD
            frame, evidence = pair(self.inputs, i, self.now)
            self.assertFalse(a.receive_depth(depth, info, replace(evidence, **change)))
            self.assertTrue(a.submit(image, frame))
            out, = drain(a)
            self.assertIsNone(json.loads(out.json_msg.data)[0]["center_xyz_m"])
            self.assertFalse(a.valves()["data"]["detections"][0]["has_depth"])
            self.assertFalse(a.trigger().success)

    def test_budget_replay_and_forged_time(self):
        a = self.new()
        f = self.send(1)
        self.assertFalse(a.submit(self.inputs[2], f))
        f, _ = pair(self.inputs, 2, self.now + 100)
        self.now += 100
        self.assertFalse(a.submit(self.inputs[2], f))
        self.assertEqual(a.stats()["throttled"], 1)
        self.assertFalse(a.submit(self.inputs[2], replace(f, seq=3, image_stamp_ns=1)))
        self.assertEqual(drain(a), [])
        self.assertFalse(a.trigger().success)

    def test_failure_retires_stream(self):
        def fail(job, tracker):
            raise ValueError("conversion")
        a = self.new(fail)
        self.send(1)
        self.assertEqual(drain(a), [])
        self.assertEqual(a.stats()["failed"], 1)
        self.assertFalse(a.trigger().success)

    def test_expired_work_cannot_revive_stable_target(self):
        def slow(job, tracker):
            if job.frame.seq == 11:
                return self.block(job, tracker)
            return run_callback(job, tracker)

        a = self.new(slow)
        for seq in range(1, 11):
            self.send(seq)
            drain(a)
        self.assertTrue(a.trigger().success)
        self.send(11)
        self.assertTrue(self.entered.wait(2))
        self.now += 500_000_001
        self.assertFalse(a.trigger().success)
        self.assertFalse(a.stable_xyz("q")["header"]["valid"])
        self.assertFalse(self.sent[-1][1]["valid"])
        before = len(self.sent)
        self.release.set()
        self.assertEqual(drain(a), [])
        self.assertEqual(len(self.sent), before)
        self.send(12)
        drain(a)
        self.assertFalse(a.trigger().success)
        self.assertEqual(a.stable_xyz("q")["reason"], "insufficient_valid_xyz_samples")

    def test_motor_outputs_before_expiry_with_controlled_clock(self):
        for source, top in (("regression", 250), ("offset", 220)):
            with self.subTest(source=source):
                a = self.new()
                self.inputs = messages(fixture(source)[top:])
                info, depth, image = self.inputs
                frame = self.send(1)
                result, = drain(a)
                reference = offline(Node, detector)
                with patch("time.monotonic", new=lambda: frame.received_ns / 1e9):
                    Node._camera_info_callback(reference, info)
                    Node._depth_callback(reference, depth)
                    Node._image_callback(reference, image)
                    expected = Node._get_xyz_3s(reference, None, Trigger.Response())
                self.assertEqual(result.json_msg.data, "[]")
                self.assertEqual(result.json_msg, reference.json_pub.msg)
                self.assertEqual(result.detection_msg, reference.detection_pub.msg)
                self.assertEqual(result.annotated_msg, reference.annotated_pub.msg)
                self.assertEqual(a.trigger(), expected)
                self.assertFalse(a.trigger().success)
                a.close()
