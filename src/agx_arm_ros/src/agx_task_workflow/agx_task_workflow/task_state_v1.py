"""Bounded v1 display projection. No workflow, storage, transport or device calls.

Create one projection per DogOps owner with its unique boot instance and ACTIVE
steps. Feed committed transitions in order on the display loop, preserving the
owner's global event sequence and monotonic observation time. Never reconstruct
those from a saved wall timestamp or a client request. For a non-None event call
state.publish(*event). Supply projection.status as StateAdapter.task_status.
Authentication and module authorization stay with the host.
"""
from collections import OrderedDict
from dataclasses import dataclass
import re
import time

_ID = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_MAX_AGE = (1 << 32) - 1
_FINAL = {"done": ("succeeded", ""), "failed": ("failed", "workflow_failed"),
          # Legacy cancel records a request, not verified physical standstill.
          "cancelled": ("unknown", "stop_unconfirmed")}


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid v1 identifier")
    return value


@dataclass(frozen=True)
class _Entry:
    seq: int
    observed_ns: int
    step: str
    phase: str
    reason: str


class TaskState:
    """One owner or externally serialized access. Reads neither acquire DogOps locks nor advance jobs."""

    def __init__(self, instance, active_steps, *, capacity=256, clock=time.monotonic_ns):
        self.instance = _identifier(instance)
        self.active = frozenset(_identifier(step) for step in active_steps)
        if not self.active or self.active.intersection({"ready", *_FINAL}):
            raise ValueError("invalid active steps")
        if type(capacity) is not int or capacity < 1:
            raise ValueError("invalid capacity")
        self.capacity = capacity
        self.clock = clock
        self._entries = OrderedDict()
        self._seq = -1
        self._stamp = 0

    def _header(self, entry, now):
        age = (now - entry.observed_ns) // 1_000_000
        valid = 0 <= age < _MAX_AGE
        return dict(source="dog_ops", instance=self.instance, seq=entry.seq,
                    observed_ns=entry.observed_ns, age_ms=age if valid else _MAX_AGE,
                    valid=valid)

    def observe(self, instance, seq, observed_ns, job, *, deleted=False):
        """Use only the job id and legacy step. Never export errors or profiles."""
        if instance != self.instance:
            return None
        now = self.clock()
        if (type(seq) is not int or not 0 <= seq < 2**64 or
                type(observed_ns) is not int or not 0 < observed_ns <= now < 2**64):
            raise ValueError("invalid task observation")
        if seq <= self._seq or observed_ns < self._stamp:
            return None
        task_id = _identifier(job["id"])
        if deleted:
            self._seq, self._stamp = seq, observed_ns
            self._entries.pop(task_id, None)
            entry = _Entry(seq, observed_ns, "deleted", "unknown", "deleted")
            return ("task/state", self._header(entry, now),
                    dict(task_id=task_id, phase=entry.phase, step=entry.step,
                         reason=entry.reason))
        step = _identifier(job["phase"])
        if step in _FINAL:
            phase, reason = _FINAL[step]
        elif step in self.active:
            phase, reason = "running", ""
        elif step == "ready":
            phase, reason = "ready", "awaiting_start"
        else:
            step, phase, reason = "unknown", "unknown", "unknown_step"

        self._seq, self._stamp = seq, observed_ns
        previous = self._entries.get(task_id)
        if previous and previous.step in _FINAL:
            return None
        entry = _Entry(seq, observed_ns, step, phase, reason)
        self._entries[task_id] = entry
        self._entries.move_to_end(task_id)
        if len(self._entries) > self.capacity:
            self._entries.popitem(last=False)
        return ("task/state", self._header(entry, now),
                dict(task_id=task_id, phase=phase, step=step, reason=reason))

    def status(self, task_id):
        """O(1) lookup. A miss stays unknown, with no fallback to poll or retry."""
        entry = self._entries[_identifier(task_id)]
        return dict(header=self._header(entry, self.clock()), task_id=task_id,
                    phase=entry.phase, reason=entry.reason)
