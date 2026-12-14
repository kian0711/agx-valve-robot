"""Optional, process-local observer for the LatestFrame timing patch.

No message, image, subscriber, viewer identity or control handle is retained.
The reader thread starts a ticket, the reader or event loop completes it.
Only the local integration owner may read snapshot(), outside the media loop.
"""
from collections import deque
from dataclasses import dataclass
from math import ceil
import threading
import time

from frame_timing import FrameTiming, summarize


@dataclass(slots=True)
class _Ticket:
    epoch: int
    seq: int
    at: int
    stamp: int | None
    viewers: int
    outcome: str | None = None
    finished: int | None = None


def _gaps(times):
    gaps = sorted((b - a) / 1e6 for a, b in zip(times, times[1:]))
    return dict(known=len(gaps), p50_p95_p99=[
        gaps[ceil(p * len(gaps)) - 1] for p in (.50, .95, .99)
    ] if gaps else None)


class LatestFrameProbe:
    def __init__(self, timing):
        if not isinstance(timing, FrameTiming):
            raise TypeError("expected a dedicated FrameTiming")
        self._timing = timing
        self._lock = threading.Lock()
        self._pending = deque(maxlen=min(32, timing.capacity))
        self._seq = 0
        self.reset(0)

    def reset(self, epoch):
        with self._lock:
            self._epoch = epoch
            self._pending.clear()
            self._lost = self._errors = 0
            self._timing.clear()

    def begin(self, epoch, at, key, viewers):
        sec, ns = key
        stamp = None
        if (type(sec) is int and type(ns) is int and 0 <= sec < 2**31
                and 0 <= ns < 10**9):
            stamp = sec * 10**9 + ns or None
        with self._lock:
            if epoch != self._epoch:
                return None
            self._seq += 1
            ticket = _Ticket(epoch, self._seq, round(at * 10**9), stamp, viewers)
            if len(self._pending) == self._pending.maxlen:
                self._lost += 1
            self._pending.append(ticket)
            return ticket

    def finish(self, ticket, outcome):
        if ticket is None:
            return
        finished = time.monotonic_ns()
        with self._lock:
            if ticket.epoch != self._epoch:
                return
            ticket.outcome = outcome
            ticket.finished = finished
            # A busy rejection can finish before the preceding loop delivery.
            # Commit terminal decisions in arrival order. Never wait for delivery.
            while self._pending and self._pending[0].outcome is not None:
                entry = self._pending.popleft()
                try:
                    # ROS2 CompressedImage supplies no trustworthy capture counter.
                    self._timing.record(received_ns=entry.at, frame=None,
                                        ingress_seq=entry.seq, source_ns=entry.stamp,
                                        outcome=entry.outcome, viewers=entry.viewers,
                                        finished_ns=entry.finished)
                except Exception:
                    # Instrumentation failure must not stop the media path.
                    self._errors += 1

    def snapshot(self, viewers):
        with self._lock:
            rows = self._timing.snapshot()
            info = dict(viewers=viewers, generation=self._epoch, pending=len(self._pending),
                        lost_records=self._lost, recording_errors=self._errors)
        # Sorting happens after releasing the lock. Keep raw stamps, ingress
        # sequence and instance private. Unknown values are represented by null.
        info.update(summarize(rows))
        accepted = [r for r in rows if r.outcome == "accepted"]
        info["accepted_arrival_gap_ms"] = _gaps([r.received_ns for r in accepted])
        info["hub_delivery_gap_ms"] = _gaps([r.received_ns + r.processing_ns for r in accepted
                                             if r.processing_ns is not None])
        last = rows[-1] if rows else None
        info.update(last_ingress_seq=last.ingress_seq if last else None,
                    last_capture_seq=last.frame if last else None,
                    last_viewers=last.viewers if last else None,
                    stamped=sum(row.source_ns is not None for row in rows))
        return info
