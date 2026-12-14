"""Offline observer. Inject only after the existing per-frame decision.

One recorder per stream and producer instance. Feed terminal decisions in
callback order on a single loop. No media/control hooks, clients, pulls, timers,
threads or I/O. Process snapshot() outside the callback. Only pass numeric
metadata. Device stamp deltas and local monotonic deltas are independent.
"""
from collections import Counter, deque
from dataclasses import dataclass
import math

from media_status_v1 import MASK, MAX_AGE, Sample, _id, _uint

OUTCOMES = ("accepted", "duplicate", "rate_limited", "busy", "expired", "unknown")


@dataclass(frozen=True, slots=True)
class Timing:
    received_ns: int
    frame: int | None
    source_gap_ns: int | None
    arrival_gap_ns: int | None
    processing_ns: int | None
    outcome: str
    source_ns: int | None = None
    ingress_seq: int | None = None
    viewers: int = 0


class FrameTiming:
    """Bounded numeric ring. Gaps never imply a particular cause or drop count."""

    def __init__(self, instance, capacity=2048):
        self.instance = _id(instance)
        if type(capacity) is not int or not 1 <= capacity <= 16384:
            raise ValueError("invalid capacity")
        self._rows = deque(maxlen=capacity)
        self.clear()

    @property
    def capacity(self):
        return self._rows.maxlen

    def clear(self):
        self._rows.clear()
        self._at = self._stamp = self._frame = None
        self.dropped = 0

    def record(self, *, received_ns, frame, source_ns, outcome, viewers, finished_ns=None,
               ingress_seq=None):
        """Return a Sample only for a new accepted frame with trusted serial/time.

        frame is a capture counter, never a request count. Unknown serials can
        be timed but cannot establish freshness. Feed the returned Sample to
        MediaStatus.update on the display loop; keep its independent expire timer.
        Report idle/disconnect transitions separately through that same publisher.
        """
        _uint(viewers, MAX_AGE)
        _uint(received_ns)
        if ingress_seq is not None:
            _uint(ingress_seq)
        if frame is not None:
            _uint(frame)
        if source_ns is not None:
            _uint(source_ns)
        if finished_ns is not None:
            _uint(finished_ns)
        if type(outcome) is not str or outcome not in OUTCOMES:
            outcome = "unknown"
        source_ns = source_ns or None
        arrival = received_ns - self._at if self._at and received_ns else None
        source = source_ns - self._stamp if source_ns and self._stamp else None
        cost = finished_ns - received_ns if received_ns and finished_ns is not None else None
        duplicate = (frame is not None and frame == self._frame) or source == 0
        if not received_ns or (arrival is not None and arrival < 0):
            outcome, arrival = "unknown", None
        else:
            self._at = received_ns
            # Ingress-only instrumentation reports the actual reader decision.
            # Its stamp filter is reset on each subscription, even after a retry.
            if duplicate and outcome == "accepted" and (ingress_seq is None or frame is not None):
                outcome = "duplicate"
            self._stamp, self._frame = source_ns, frame
        if source is not None and source < 0:
            source = None
        if cost is not None and cost < 0:
            cost = None
        self._rows.append(Timing(received_ns, frame, source, arrival, cost, outcome,
                                 source_ns, ingress_seq, viewers))
        if outcome != "accepted":
            self.dropped = (self.dropped + 1) & MASK
        elif frame is not None and viewers:
            return Sample(self.instance, viewers, self.dropped, frame, received_ns)
        return None

    def snapshot(self):
        return tuple(self._rows)


def summarize(rows):
    """Window counts and nearest-rank P50/P95/P99 in ms. No inferred losses."""
    counts = Counter(row.outcome for row in rows)
    stats = {"counts": {key: counts[key] for key in OUTCOMES}}
    for field in ("source_gap_ns", "arrival_gap_ns", "processing_ns"):
        values = sorted(v for row in rows if (v := getattr(row, field)) is not None)
        stats[field[:-3] + "_ms"] = {
            "known": len(values), "missing": len(rows) - len(values),
            "p50_p95_p99": [values[math.ceil(p * len(values)) - 1] / 1e6
                            for p in (.5, .95, .99)] if values else None,
        }
    return stats
