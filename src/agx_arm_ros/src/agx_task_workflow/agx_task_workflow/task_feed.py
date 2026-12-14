"""Opt-in DogOps owner with a bounded handoff to the v1 display loop.

Use StateAdapter(task_status=owner.feed.status). On the single display loop
call state.publish(*event) for each event from owner.feed.take(). No callbacks
under workflow locks. On a gap requery by task id. Saved wall times from a
previous process are never replayed as fresh monotonic observations.
"""
from collections import deque
import threading
import time
import uuid

from .dog_ops_workflow import ACTIVE, DogOps
from .task_state_v1 import TaskState


class TaskFeed:
    def __init__(self, *, capacity=256, backlog=64):
        if type(backlog) is not int or backlog < 1:
            raise ValueError("invalid backlog")
        self._state = TaskState(uuid.uuid4().hex, ACTIVE, capacity=capacity)
        self._pending = deque(maxlen=backlog)
        self._lock = threading.Lock()
        self._seq = self._dropped = self._errors = 0

    def _record(self, job, stamp, *, deleted=False):
        # Workflow writes are serialized by DogOps. Never take that lock here.
        with self._lock:
            self._seq += 1
            try:
                event = self._state.observe(self._state.instance, self._seq,
                                            stamp, job, deleted=deleted)
                if event is not None:
                    if len(self._pending) == self._pending.maxlen:
                        self._dropped += 1
                    self._pending.append(event)
            except Exception:
                # Display failures cannot fail an already persisted transition.
                self._errors += 1

    def status(self, task_id):
        with self._lock:
            return self._state.status(task_id)

    def take(self):
        """Transfer ownership in O(1). Network work belongs outside both locks."""
        with self._lock:
            result = self._pending
            self._pending = deque(maxlen=result.maxlen)
            return result

    def diagnostics(self):
        with self._lock:
            return dict(seq=self._seq, pending=len(self._pending),
                        dropped=self._dropped, errors=self._errors)


class ReportingDogOps(DogOps):
    """Select at construction instead of creating a second workflow owner."""

    def __init__(self, bridge, data_file, *, capacity=256, backlog=64):
        self.feed = TaskFeed(capacity=capacity, backlog=backlog)
        super().__init__(bridge, data_file)

    def _event(self, job, message, **facts):
        stamp = time.monotonic_ns()
        super()._event(job, message, **facts)
        self.feed._record(job, stamp)

    def job_delete(self, job_id):
        with self._lock:
            stamp = time.monotonic_ns()
            result = super().job_delete(job_id)
            self.feed._record(result, stamp, deleted=True)
            return result
