"""Pure metadata replay. No camera, service or Web host."""
import unittest

from frame_timing import FrameTiming, Timing, summarize
from media_status_v1 import MASK, MediaStatus, SECOND


class TimingReplay(unittest.TestCase):
    def setUp(self):
        self.recorder = FrameTiming("boot.A", 8)
        self.now = 5 * SECOND
        self.sent = []

        def publish(*args):
            self.sent.append(args)
            return True

        self.status = MediaStatus(publish, "color", "boot.A", clock=lambda: self.now)

    def feed(self, serial, reason="accepted", *, stamp=None, viewers=1):
        self.now += 70_000_000
        sample = self.recorder.record(frame=serial, received_ns=self.now - 4_000_000,
                                      source_ns=stamp, outcome=reason, viewers=viewers,
                                      finished_ns=self.now)
        if sample is not None:
            self.status.update(sample)
        return sample

    def test_reason_counts_preserve_source_time_and_expiry(self):
        self.feed(10, stamp=123)
        self.feed(10, stamp=123)
        self.feed(11, "rate_limited")
        self.feed(12, "busy")
        self.feed(13, "expired")
        self.feed(14, "unspecified diagnostic detail")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.feed(15).dropped, 5)
        topic, header, data = self.sent[-1]
        self.assertEqual(topic, "media/status")
        self.assertEqual(header["observed_ns"], self.now - 4_000_000)
        self.assertEqual((header["age_ms"], header["instance"]), (4, "boot.A"))
        self.assertEqual((data["fps"], data["dropped"]), (2., 5))
        rows = self.recorder.snapshot()
        self.assertNotIn("diagnostic", repr(rows))
        report = summarize(rows)
        self.assertEqual(report["counts"], dict(accepted=2, duplicate=1, rate_limited=1,
                                                 busy=1, expired=1, unknown=1))
        self.assertEqual(report["processing_ms"]["p50_p95_p99"], [4.] * 3)
        self.assertEqual(len(self.sent), 2)
        self.now += SECOND
        self.assertEqual(self.status.expire(), "expired")
        self.assertFalse(self.sent[-1][1]["valid"])

    def test_distinct_clocks_and_unknown_gaps(self):
        self.feed(100, stamp=10**18)
        self.feed(103, stamp=10**18 + 200_000_000)
        self.feed(104, stamp=3)
        self.feed(None, stamp=0)
        self.assertIsNone(self.feed(105, viewers=0))
        report = summarize(self.recorder.snapshot())
        self.assertEqual(report["source_gap_ms"]["p50_p95_p99"], [200.] * 3)
        self.assertEqual(report["source_gap_ms"]["missing"], 4)
        self.assertEqual(report["arrival_gap_ms"]["p50_p95_p99"], [70.] * 3)
        self.assertEqual(self.recorder.dropped, 0)
        self.assertEqual(len(self.sent), 3)

    def test_bounded_isolated_metadata_and_wrap(self):
        for capacity in (0, True, 16385):
            with self.assertRaises(ValueError):
                FrameTiming("boot.A", capacity)
        self.recorder.dropped = MASK
        self.feed(MASK, "busy")
        self.assertEqual(self.feed(0).dropped, 0)
        for i in range(1, 400):
            self.feed(i, "busy")
        rows = self.recorder.snapshot()
        self.assertEqual((len(rows), rows[0].frame, rows[-1].frame), (8, 392, 399))
        self.assertEqual(summarize(rows)["counts"]["busy"], 8)
        self.assertFalse(hasattr(rows[0], "__dict__"))
        self.assertIsInstance(rows[0], Timing)
        with self.assertRaises(ValueError):
            self.feed(b"no_payloads")
        self.assertEqual(self.recorder.snapshot(), rows)

    def test_unknown_clock_or_late_completion_never_refreshes(self):
        self.feed(1)
        for at in (0, 42):
            self.assertIsNone(self.recorder.record(received_ns=at, frame=2, source_ns=0,
                                                   outcome="accepted", viewers=1,
                                                   finished_ns=1))
        self.assertEqual(summarize(self.recorder.snapshot())["counts"]["unknown"], 2)
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
