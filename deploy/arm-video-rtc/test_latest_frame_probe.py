"""Exercise the active source and an in-memory application of the optional patch.

Nothing in this test initializes ROS or opens a network connection.
"""
from array import array
import asyncio
from collections import deque
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import threading
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import latest_frame_probe
from frame_timing import FrameTiming
from latest_frame_probe import LatestFrameProbe
import ros_frames

ROOT = Path(__file__).resolve().parent
BASE = "e21da419c564419b57f5b2a6b7511860fe515c9035ac4f68ad4e0d8fbade5a7d"


def instrumented():
    path = ROOT / "ros_frames.py"
    if hashlib.sha256(path.read_bytes()).hexdigest() != BASE:
        raise RuntimeError("review the timing patch against the changed reader")
    source = subprocess.check_output(
        ["patch", "--silent", "--batch", "--forward", "--fuzz=0", "--no-backup-if-mismatch",
         "--reject-file=-", "--output=-", str(path)],
        input=(ROOT / "latest_frame_timing.patch").read_bytes())
    module = ModuleType("timed_reader_fixture")
    exec(compile(source, "<in-memory LatestFrame>", "exec"), module.__dict__)
    return module


def jpeg():
    pixels = np.random.default_rng(112).integers(0, 256, (480, 640, 3), dtype=np.uint8)
    return array("B", cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes())


def message(data, stamp):
    sec, ns = divmod(stamp, 10**9)
    return NS(header=NS(stamp=NS(sec=sec, nanosec=ns)), data=data)


class Reader:
    """Fake executor/node/loop. The production callback and decoder run unchanged."""

    def __init__(self, module, timing=None, *, clock=None):
        self.module = module
        kwargs = {} if timing is None else {"timing": timing}
        self.hub = module.LatestFrame({1: True}, 15, **kwargs)
        self.hub.node = self
        self.clock = clock
        self.queue = deque()
        self.stop = threading.Event()
        self.created = self.destroyed = self.shutdowns = 0

    def create_subscription(self, kind, topic, callback, qos):
        assert kind is NS and topic == ros_frames.TOPIC
        assert qos.depth == 1 and qos.reliability == "best_effort"
        self.created += 1
        self.callback = callback
        return callback

    def destroy_subscription(self, sub):
        assert self.callback is sub
        self.callback = None
        self.destroyed += 1

    def add_node(self, node):
        assert node is self

    def remove_node(self, node):
        assert node is self

    def shutdown(self):
        self.shutdowns += 1

    def spin_once(self, timeout_sec):
        assert timeout_sec == .12
        try:
            next(self.steps)()
        except StopIteration:
            self.stop.set()

    def call_soon_threadsafe(self, fn, *args):
        self.queue.append((fn, args))

    def deliver(self):
        fn, args = self.queue.popleft()
        fn(*args)

    def run(self, steps):
        self.steps = iter(steps)
        self.stop.clear()
        modules = {"rclpy": ModuleType("rclpy"), "sensor_msgs": ModuleType("sensor_msgs"),
                   "rclpy.executors": NS(SingleThreadedExecutor=lambda: self),
                   "rclpy.qos": NS(QoSProfile=NS, ReliabilityPolicy=NS(BEST_EFFORT="best_effort")),
                   "sensor_msgs.msg": NS(CompressedImage=NS)}
        clock = self.clock or self.module.time
        with patch.dict(sys.modules, modules), patch.object(self.module, "time", clock), \
                patch.object(latest_frame_probe, "time", clock):
            self.hub.read(self, self.stop, self.hub.generation)


class Integration(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.timed = instrumented()
        cls.data = jpeg()

    def replay(self, module, timing=None):
        now = 100.0
        clock = NS(monotonic=lambda: now, monotonic_ns=lambda: round(now * 1e9))
        reader = Reader(module, timing, clock=clock)
        hub = reader.hub
        frames = []
        stamp = 1_700_000_000_000_000_000

        def receive(ms, key, *, wait=False, broken=False):
            def step():
                nonlocal now
                now = 100.0 + ms / 1000
                reader.callback(message(b"bad" if broken else self.data, key))
                if not wait and reader.queue:
                    reader.deliver()
                    self.assertEqual(hub.image.shape, (540, 480))
                    frames.append((hub.seq, hub.at, hashlib.sha256(hub.image).hexdigest()))
            return step

        def expire():
            nonlocal now
            now += 1
            reader.deliver()

        # Initial due = t0 - 15 ms + 1/15 s. The existing 3 ms tolerance
        # therefore admits arrivals from t0 + 48.666... ms onwards.
        reader.run([receive(0, stamp, wait=True), receive(2, stamp+1, wait=True),
                    reader.deliver, receive(4, stamp+1), receive(48.5, stamp+2),
                    lambda: hub.sessions.update({2: True}), receive(48.8, stamp+3),
                    receive(140, stamp+4, broken=True), receive(150, 0), receive(240, 0),
                    receive(320, stamp+5, wait=True), expire])
        self.assertEqual((reader.created, reader.destroyed, reader.shutdowns), (1, 1, 1))
        self.assertFalse(reader.queue)
        counts = hub.fetches, hub.skipped, hub.duplicates, hub.errors
        self.assertEqual(counts, (4, 3, 1, 1))
        return (frames, counts, hub.at, hub.seq), hub

    def test_differential_and_local_snapshot(self):
        baseline, _ = self.replay(ros_frames)
        disabled, off = self.replay(self.timed)
        self.assertIsNone(off.local_timing())
        timing = FrameTiming("offline")
        observed, hub = self.replay(self.timed, timing)
        self.assertEqual(baseline, disabled)
        self.assertEqual(baseline, observed)
        rows = timing.snapshot()
        self.assertEqual([r.outcome for r in rows], ["accepted", "busy", "duplicate",
                         "rate_limited", "accepted", "unknown", "accepted", "accepted", "expired"])
        self.assertEqual([r.ingress_seq for r in rows], list(range(1, 10)))
        self.assertTrue(all(r.frame is None for r in rows))
        self.assertEqual(rows[0].source_ns, 1_700_000_000_000_000_000)
        self.assertEqual(rows[0].received_ns, 100_000_000_000)
        self.assertEqual(rows[1].arrival_gap_ns, 2_000_000)
        self.assertEqual(rows[1].source_gap_ns, 1)
        self.assertIsNone(rows[6].source_ns)
        self.assertEqual([r.viewers for r in rows], [1]*4 + [2]*5)
        snapshot = hub.local_timing()
        self.assertEqual(snapshot["viewers"], 2)
        self.assertIsNone(snapshot["last_capture_seq"])
        self.assertEqual(snapshot["last_ingress_seq"], 9)
        self.assertEqual(snapshot["counts"]["accepted"], 4)
        self.assertEqual(snapshot["accepted_arrival_gap_ms"]["known"], 3)
        self.assertEqual(snapshot["hub_delivery_gap_ms"]["p50_p95_p99"], [90., 101.2, 101.2])
        self.assertNotIn("offline", json.dumps(snapshot))
        self.assertNotIn(str(rows[0].source_ns), json.dumps(snapshot))
        snapshot["counts"]["accepted"] = 100
        self.assertEqual(hub.local_timing()["counts"]["accepted"], 4)

    async def test_no_demand_no_reader(self):
        hub = self.timed.LatestFrame({}, 15, timing=FrameTiming("offline"))
        with patch.object(hub, "read") as read:
            worker = asyncio.create_task(hub.serve())
            await asyncio.sleep(.01)
            worker.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await worker
            read.assert_not_called()
        self.assertEqual(hub.local_timing()["pending"], 0)

    def test_stop_late_delivery_and_rejoin(self):
        timing = FrameTiming("offline")
        reader = Reader(self.timed, timing)
        hub = reader.hub
        msg = message(self.data, 789)
        reader.run([lambda: reader.callback(msg), reader.deliver,
                    lambda: reader.callback(msg), hub.sessions.clear])
        self.assertIsNotNone(hub.image)
        hub.reset()
        self.assertIsNone(hub.image)
        self.assertEqual((hub.at, timing.snapshot()), (0, ()))
        self.assertEqual(hub.local_timing()["viewers"], 0)
        self.assertEqual(reader.destroyed, reader.created)
        hub.sessions[2] = True
        reader.run([lambda: reader.callback(msg), hub.sessions.clear])
        hub.reset()
        reader.deliver()
        self.assertIsNone(hub.image)
        self.assertEqual(timing.snapshot(), ())
        hub.sessions[3] = True
        reader.run([lambda: reader.callback(msg), reader.deliver])
        row, = timing.snapshot()
        self.assertEqual((row.viewers, row.outcome), (1, "accepted"))
        self.assertIsNone(row.arrival_gap_ns)

    def test_resubscription_uses_reader_duplicate_scope(self):
        timing = FrameTiming("offline")
        reader = Reader(self.timed, timing)
        msg = message(self.data, 1234)
        for _ in range(2):
            reader.run([lambda: reader.callback(msg), reader.deliver])
        self.assertEqual(reader.hub.fetches, 2)
        self.assertEqual(reader.hub.local_timing()["counts"]["accepted"], 2)
        self.assertEqual(reader.hub.local_timing()["counts"]["duplicate"], 0)

    def test_bounded_late_and_observer_failure(self):
        timing = FrameTiming("offline", capacity=3)
        probe = LatestFrameProbe(timing)
        old = probe.begin(0, 1., (0, 0), 1)
        for i in range(1, 8):
            probe.finish(probe.begin(0, 1. + i, (0, i), 1), "busy")
        probe.finish(old, "accepted")
        self.assertEqual(probe.snapshot(1)["lost_records"], 1)
        self.assertEqual(len(timing.snapshot()), 3)
        probe.reset(1)
        self.assertIsNone(probe.begin(0, 2., (1, 0), 1))
        with patch.object(timing, "record", side_effect=RuntimeError):
            observed, hub = self.replay(self.timed, timing)
        self.assertEqual(observed, self.replay(ros_frames)[0])
        self.assertEqual(hub.local_timing()["recording_errors"], 9)


if __name__ == "__main__":
    unittest.main()
