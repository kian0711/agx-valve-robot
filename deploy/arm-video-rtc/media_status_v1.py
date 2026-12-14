"""Offline publisher for StateAdapter.publish, one instance per producer and stream.

Feed ordered, trusted metadata on the display loop, independently of Web reads.
Never reconstruct arrival time from a health query, device stamp or wall clock.
The host calls expire() on its own timer, even during silence. No I/O or timers
are created here. On restart construct a new publisher with a new instance ID.
Example: feed = MediaStatus(state.publish, "color", boot_instance)
         feed.update(Sample(boot_instance, viewers, dropped, frame_id, reception_ns))
Use trusted metadata for every new frame and any viewer/source transitions.
The current sidecar's aggregate health counters alone cannot supply frame IDs.
"""
from collections import deque
from dataclasses import dataclass
import re
import time

SECOND = 1_000_000_000
MAX_AGE = (1 << 32) - 1
MASK = (1 << 64) - 1


def _uint(value, limit=MASK):
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError("invalid unsigned counter")
    return value


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value):
        raise ValueError("invalid v1 ID")
    return value


@dataclass(frozen=True)
class Sample:
    instance: str
    viewers: int
    dropped: int  # producer's cumulative uint64, not inferred from sequence gaps
    frame: int | None = None  # source capture serial, never a poll or encode count
    received_ns: int | None = None  # first trusted Jetson monotonic receipt
    valid: bool = True
    connected: bool = True


def _forward(new, old):
    # Serial arithmetic. A reset needs a new instance, not a synthetic wrap.
    return 0 < ((new - old) & MASK) < (1 << 63)


class MediaStatus:
    """Single writer. Local reasons are deliberately absent from the v1 wire."""

    def __init__(self, publish, stream, instance, *, clock=time.monotonic_ns,
                 ttl_ns=SECOND):
        self._publish = publish
        self.stream, self.instance = _id(stream), _id(instance)
        self.clock = clock
        self.ttl = _uint(ttl_ns, MAX_AGE * 1_000_000)
        if not self.ttl:
            raise ValueError("positive frame lifetime required")
        self._seq = self._at = self._floor = self._now = 0
        self._frame = self._drops = None
        self.frame_wraps = self.drop_wraps = 0
        self._viewers = 0
        self._recent = deque()
        self.state = "unknown"
        self._last = None

    def _time(self):
        now = _uint(self.clock())
        if now < self._now:
            raise ValueError("monotonic clock regressed, replace publisher")
        self._now = now
        return now

    def _emit(self, now, state):
        self.state = state
        if state != "live":
            self._recent.clear()
        while self._recent and self._recent[0] <= now - SECOND:
            self._recent.popleft()
        age = min(MAX_AGE, (now - self._at) // 1_000_000) if self._at else MAX_AGE
        data = dict(stream=self.stream, fps=float(len(self._recent)),
                    dropped=self._drops, viewers=self._viewers)
        # Repeated queries do not increment seq, reset age or create WS traffic.
        key = (self._at, state, *data.values())
        if key == self._last:
            return
        if self._seq == MASK:
            raise OverflowError("new instance required before header seq wraps")
        self._seq += 1
        header = dict(source="Media", instance=self.instance, seq=self._seq,
                      observed_ns=self._at, valid=state == "live", age_ms=age)
        if self._publish("media/status", header, data):
            self._last = key
        else:
            raise RuntimeError("retired or conflicting publisher")

    def expire(self):
        """Invalidate a silent producer without a frame, viewer or lease request."""
        now = self._time()
        if self.state == "live" and now - self._at >= self.ttl:
            self._emit(now, "expired")
        return self.state

    def update(self, sample):
        """Return local classification. fps counts distinct valid frames in (t-1s,t]."""
        if sample.instance != self.instance:
            return "foreign"
        _uint(sample.viewers, MAX_AGE)
        _uint(sample.dropped)
        if type(sample.valid) is not bool or type(sample.connected) is not bool:
            raise ValueError("invalid frame flags")
        if sample.frame is not None:
            _uint(sample.frame)
        self.expire()
        now = self._now
        at = sample.received_ns
        same = sample.frame is not None and sample.frame == self._frame
        if (sample.frame is not None and self._frame is not None and not same
                and not _forward(sample.frame, self._frame)):
            return "late"
        if self._drops is not None and sample.dropped != self._drops:
            if not _forward(sample.dropped, self._drops):
                return "counter_regression"
        if not sample.viewers or not sample.connected:
            state = "idle" if not sample.viewers else "disconnected"
        elif (sample.frame is None or type(at) is not int or not 0 < at <= now):
            state = "unknown"
        elif not sample.valid:
            state = "invalid"
        else:
            state = None
        if not state and not same and at <= max(self._floor, self._at):
            return "late"
        if (same and not state and self.state == "live" and
                (self._drops, self._viewers) == (sample.dropped, sample.viewers)):
            return "duplicate"
        if self._drops is not None and sample.dropped < self._drops:
            self.drop_wraps += 1
        if sample.frame is not None and self._frame is not None and sample.frame < self._frame:
            self.frame_wraps += 1
        self._drops, self._viewers = sample.dropped, sample.viewers
        if state:
            # Fence off callbacks queued before loss of demand or validity.
            self._floor = now
            if sample.frame is not None:
                self._frame = sample.frame
                if not same and type(at) is int and self._at < at <= now:
                    self._at = at
            self._emit(now, state)
            return state
        if same:
            state = "waiting" if self.state in ("idle", "disconnected") else self.state
            self._emit(now, state)
            return "duplicate"
        recovering = self._seq > 0 and self.state != "live"
        self._frame, self._at = sample.frame, at
        if now - at >= self.ttl:
            self._emit(now, "expired")
            return "expired"
        self._recent.append(at)
        self._emit(now, "live")
        return "recovered" if recovering else "live"
