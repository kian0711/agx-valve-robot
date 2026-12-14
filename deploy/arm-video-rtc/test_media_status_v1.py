"""Offline contract, real Web snapshot/WS cache and common-input cadence tests."""
import json
from pathlib import Path
import sys
import unittest

from media_status_v1 import MASK, MAX_AGE, SECOND, MediaStatus, Sample
from replay_cadence import legacy, native, stats, synthetic

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src/agx_arm_ros/src"
sys.path[:0] = [str(SRC / name) for name in ("agx_studio_web", "agx_studio_common")]
from agx_studio_web.state_v1 import StateAdapter
from agx_studio_common.frame_budget import FrameBudget

MS = 1_000_000


class Status(unittest.TestCase):
    def setUp(self):
        self.now = 10 * SECOND
        self.web = StateAdapter(lambda: self.now)
        self.media = self.publisher()
        self.ws = self.web.subscribe("/ws/v1/state", dict(type="subscribe", modules=["media"]))

    def publisher(self, stream="color", instance="boot.A"):
        return MediaStatus(self.web.publish, stream, instance, clock=lambda: self.now)

    def item(self):
        status, body = self.web.http("GET", "/api/v1/state?modules=media")
        self.assertEqual(status, 200)
        return body["items"][0]

    def feed(self, frame, *, viewers=1, delay=0, dropped=0, **flags):
        return self.media.update(Sample("boot.A", viewers, dropped, frame,
                                        self.now - delay, **flags))

    def test_contract_and_passive_queries(self):
        spec = json.loads((ROOT / "docs/interfaces.v1.json").read_text())
        topic = next(x for x in spec["interfaces"] if x["path"] == "media/status")
        self.assertEqual((topic["policy"], topic["owner"]), ("latest", "Media"))
        self.feed(42, delay=80 * MS, dropped=MASK)
        row, = self.ws.pull()["items"]
        self.assertEqual(row["path"], spec["namespace"] + "/" + topic["path"])
        self.assertEqual(row["data"], dict(stream="color", fps=1., dropped=str(MASK), viewers=1))
        self.assertEqual(row["header"], dict(source="Media", instance="boot.A", seq="1",
                                              observed_ns=str(self.now - 80 * MS),
                                              valid=True, age_ms=80))
        self.now += 40 * MS
        for _ in range(100):
            self.assertEqual(self.item()["header"]["age_ms"], 120)
        self.assertEqual(self.feed(42, dropped=MASK), "duplicate")
        self.assertEqual(self.ws.pull()["items"], [])
        self.assertEqual(self.item()["header"]["age_ms"], 120)
        self.feed(42, viewers=2, dropped=MASK)
        self.assertEqual(self.item()["header"]["observed_ns"], row["header"]["observed_ns"])
        self.assertEqual(self.item()["data"]["viewers"], 2)

    def test_silence_and_recovery(self):
        self.feed(1)
        self.now += SECOND - 1
        self.assertEqual(self.media.expire(), "live")
        self.now += 1
        self.assertEqual(self.media.expire(), "expired")
        self.assertFalse(self.item()["header"]["valid"])
        self.assertEqual(self.item()["data"]["fps"], 0.)
        self.assertEqual(self.feed(1), "duplicate")
        self.assertEqual(self.item()["header"]["age_ms"], 1000)
        self.assertEqual(self.feed(2), "recovered")
        self.assertTrue(self.item()["header"]["valid"])
        self.now += 2 * SECOND
        self.assertEqual(self.feed(3, delay=SECOND), "expired")
        self.assertFalse(self.item()["header"]["valid"])

    def test_idle_disconnect_invalid_and_queued_frames(self):
        self.assertEqual(self.media.update(Sample("boot.A", 0, 0)), "idle")
        self.assertEqual(self.item()["header"]["age_ms"], MAX_AGE)
        self.assertFalse(self.item()["header"]["valid"])
        for i, (reason, flags) in enumerate([("idle", dict(viewers=0)),
                                            ("disconnected", dict(connected=False)),
                                            ("invalid", dict(valid=False))]):
            self.now += 80 * MS
            self.feed(i + 1)
            self.now += MS
            self.assertEqual(self.feed(i + 1, **flags), reason)
            self.assertFalse(self.item()["header"]["valid"])
            self.assertEqual(self.feed(i + 1), "duplicate")
            self.assertFalse(self.item()["header"]["valid"])
            self.assertEqual(self.feed(i + 2, delay=MS), "late")
        self.now += MS
        self.assertEqual(self.feed(4), "recovered")

    def test_unknown_and_invalid_inputs(self):
        for i, value in enumerate([None, True, float("nan"), 0, -1, self.now + 1]):
            self.assertEqual(self.media.update(Sample("boot.A", 1, 0, i, value)), "unknown")
            self.assertFalse(self.item()["header"]["valid"])
        for kwargs in (dict(viewers=True), dict(viewers=1 << 32), dict(dropped=-1),
                       dict(dropped=1 << 64), dict(valid=1), dict(connected="yes")):
            with self.assertRaises(ValueError):
                self.feed(9, **kwargs)
        with self.assertRaises(ValueError):
            self.publisher("bad/id")
        self.now -= 1
        with self.assertRaises(ValueError):
            self.media.expire()

    def test_serial_wrap_and_late_samples(self):
        self.feed(MASK, dropped=MASK)
        self.now += 60 * MS
        self.assertEqual(self.feed(0, dropped=0), "live")
        self.assertEqual(self.item()["data"]["dropped"], "0")
        self.assertEqual(self.item()["data"]["fps"], 2.)
        self.assertEqual(self.feed(MASK, dropped=MASK), "late")
        self.assertEqual(self.feed(1, dropped=MASK), "counter_regression")
        self.assertEqual(self.feed(1 << 63), "late")
        self.assertEqual(self.item()["header"]["seq"], "2")
        self.assertEqual((self.media.frame_wraps, self.media.drop_wraps), (1, 1))
        self.media._seq = MASK
        self.now += MS
        with self.assertRaises(OverflowError):
            self.feed(1)

    def test_restart_and_independent_series(self):
        self.feed(1)
        other = self.publisher("valve")
        other.update(Sample("boot.A", 1, 1, 9, self.now))
        new = self.publisher(instance="boot.B")
        new.update(Sample("boot.B", 1, 0, 0, self.now))
        self.now += MS
        self.assertEqual(new.update(Sample("boot.A", 1, 0, 2, self.now)), "foreign")
        with self.assertRaises(RuntimeError):
            self.feed(2)
        rows = self.ws.pull()["items"]
        self.assertEqual({r["series"]: r["header"]["instance"] for r in rows},
                         {"color": "boot.B", "valve": "boot.A"})

    def test_common_trace_reaches_real_web_cache(self):
        start = self.now
        trace = synthetic(loss=14, late=65)
        chosen = native(trace)
        for index, (at, serial) in enumerate(chosen):
            receipt = start + round(at * SECOND)
            self.now = receipt + 5 * MS
            drops = serial - serial // 14 - index - 1
            self.feed(serial, delay=5 * MS, dropped=drops)
            self.now += 15 * MS
            self.assertEqual(self.feed(serial, dropped=drops), "duplicate")
        row, = self.ws.pull()["items"]
        self.assertEqual(row["header"]["seq"], str(len(chosen)))
        self.assertEqual(row["header"]["observed_ns"], str(receipt))
        self.assertEqual(row["header"]["age_ms"], 20)
        self.assertEqual(row["data"]["dropped"], str(len(trace) - len(chosen)))
        self.now = receipt + SECOND
        self.media.expire()
        row, = self.ws.pull()["items"]
        self.assertFalse(row["header"]["valid"])
        self.assertEqual(row["header"]["age_ms"], 1000)

    def test_trailing_window_and_latest_only(self):
        for i in range(21):
            self.feed(i)
            self.now += 50 * MS
        row, = self.ws.pull()["items"]
        self.assertEqual(row["header"]["seq"], "21")
        self.assertEqual(row["data"]["fps"], 20.)


class Cadence(unittest.TestCase):
    def test_old_poll_is_not_a_new_frame(self):
        trace = synthetic()
        old, polls = legacy(trace, 60)
        budget = FrameBudget(10)
        admitted = [i for t, i in trace if budget.admit("color", t)]
        self.assertEqual([i for t, i in old], admitted)
        self.assertEqual((polls, len(old), len(native(trace))), (883, 450, 900))

    def test_gate_and_upstream_loss_separately(self):
        jitter = synthetic(late=65)
        self.assertLess(len(native(jitter)), len(jitter))
        self.assertEqual(native(jitter, .008), jitter)
        missing = synthetic(loss=14)
        self.assertEqual(native(missing), missing)
        self.assertAlmostEqual(stats(native(missing), 60)[3], 133.33)
        for trace in (jitter, missing, synthetic(loss=14, late=65)):
            for tolerance in (.003, .008, None):
                rows = native(trace, tolerance)
                self.assertEqual(len(rows), len({i for _, i in rows}))
                self.assertTrue(set(rows) <= set(trace))

    def test_repeat_and_busy_source(self):
        self.assertEqual(native([(0., 1), (.07, 1), (.08, 2)]), [(0., 1), (.08, 2)])
        fast = [(i / 30, i + 1) for i in range(1800)]
        for tolerance in (.003, .008):
            self.assertEqual(len(native(fast, tolerance)), 900)


if __name__ == "__main__":
    unittest.main()
