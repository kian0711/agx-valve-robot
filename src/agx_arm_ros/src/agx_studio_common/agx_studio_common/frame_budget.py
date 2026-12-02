"""Monotonic per-stream admission budget; never queue old images to catch up."""
import math


class FrameBudget:
    def __init__(self, hz):
        if not math.isfinite(hz) or not 0 < hz <= 60:
            raise ValueError('Image processing rate must be finite and in (0, 60] Hz')
        self.period = 1.0 / hz
        self.last = {}
        self.accepted = 0
        self.dropped = 0

    def admit(self, stream, now):
        if not math.isfinite(now):
            self.dropped += 1
            return False
        previous = self.last.get(stream)
        if previous is not None and 0 <= now - previous < self.period - 1e-9:
            self.dropped += 1
            return False
        self.last[stream] = now
        self.accepted += 1
        return True

    def snapshot(self):
        return dict(max_hz=1 / self.period, accepted=self.accepted, dropped=self.dropped)
