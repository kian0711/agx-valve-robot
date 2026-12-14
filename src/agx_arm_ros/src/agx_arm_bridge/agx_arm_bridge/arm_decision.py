"""Single-writer Arm policy for isolated evaluation. No device or service entry point."""
from collections import OrderedDict, deque
from copy import deepcopy
from dataclasses import dataclass
import math
import re
from functools import wraps
from threading import current_thread
from uuid import uuid4

from .joystick_vector import vector_command
from .offline_feedback import JOINTS, MS, Observation, Standstill, finite, uint, vector

PREFIX = "/robot/v1/"
FRAMES = {"arm/jog", "arm/joint_jog", "arm/heartbeat", "gripper/velocity"}
ACTIONS = {"arm/move_to_pose", "gripper/move"}
SPACES = {"xyz", "rpy", "joint", "gripper"}


def identifier(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value)


@dataclass(frozen=True, eq=False)
class Binding:
    """Capability issued by the harness after simulated authentication."""
    instance: str
    source: str
    client: str
    session: str
    seq: int
    allow_all: bool
    fixed_button: bool


def writer(method):
    """All transitions, including observation and queue consumption, run serially."""
    @wraps(method)
    def invoke(self, *args, **kwargs):
        if current_thread() is not self._writer or self._busy:
            raise RuntimeError("Arm decision requires a non-reentrant single writer")
        self._busy = True
        try:
            return method(self, *args, **kwargs)
        finally:
            self._busy = False
    return invoke


def bounded_packet(p):
    """Bound retained event, latest, queue and task values, including extra fields."""
    def scalar(x):
        t = type(x)
        return (x is None or t in (bool, float) or t is int and x.bit_length() <= 64
                or t is str and len(x) <= 100)

    def field(x):
        return (scalar(x) or type(x) in (list, tuple) and len(x) <= 7 and all(map(scalar, x)))

    return len(p) <= 24 and all(
        type(k) is str and len(k) <= 100 and (field(v) or (
            k == "target" and type(v) is dict and len(v) <= 3
            and all(type(name) is str and len(name) <= 100 and field(value)
                    for name, value in v.items()))) for k, v in p.items())


class ArmDecisionCore:
    """One instance per trusted writer. read_input returns (monotonic_ns, Observation).

    Binding, callbacks and feedback are privileged host calls. The packet is data
    only. There is deliberately no executor, actuator, I/O or automatic recovery.
    """

    def __init__(self, read_input, capacity=8, *, action_budget_ms=15000,
                 live_limit=64, client_limit=256, task_limit=1024, receipt_limit=128):
        self._writer = current_thread()
        self._busy = False
        self._read_input = read_input
        for limit in (live_limit, client_limit, task_limit, receipt_limit):
            if not uint(limit) or not limit:
                raise ValueError("positive retention limits required")
        self._live_limit = live_limit
        self._client_limit = client_limit
        self._task_limit = task_limit
        self._receipt_limit = receipt_limit
        if not uint(capacity) or not capacity:
            raise ValueError("positive queue capacity required")
        self.capacity = capacity
        if not uint(action_budget_ms) or not action_budget_ms:
            raise ValueError("positive replay budget required")
        self.action_budget_ms = action_budget_ms
        self.instance = uuid4().hex
        self._issued = set()
        self._high = {}
        self._closed = OrderedDict()
        self._queue = deque()
        self._events = deque(maxlen=16)
        self._serial = 0
        self._event_seq = 0
        self._stop_count = 0
        self._requests = {}
        self._tasks = {}
        self.owner = self.space = self.stop = self.action = None
        self._frame = self._original = self._latest = self._deadline = None
        self._last_grip = None
        self._grip_result = None
        self._last_grip_evidence_ns = -1
        self._last_received = -1
        self._last_time = -1

    @writer
    def bind(self, source, client, session, seq, *, authorized, centered=False, allow_all=False,
             fixed_button=False):
        """Harness-only. G11 centered represents completion of its original arming gate."""
        if (authorized is not True or type(source) is not str
                or source not in ("Web", "G11", "Task")
                or not identifier(client) or not identifier(session) or not uint(seq)
                or (source == "G11" and centered is not True)
                or seq <= self._high.get((source, client), -1)):
            raise ValueError("invalid or unarmed binding")
        # Never evict high-water marks. An old client must not become new again.
        if (source, client) not in self._high and len(self._high) >= self._client_limit:
            raise ValueError("client_history_full")
        if len(self._issued) >= self._live_limit:
            raise ValueError("live_bindings_full")
        key = Binding(self.instance, source, client, session, seq, allow_all is True,
                      source == "Web" and fixed_button is True)
        self._high[source, client] = seq
        self._issued.add(key)
        return key

    def _read(self):
        now, sample = self._read_input()
        if not uint(now) or now < self._last_time:
            raise ValueError("invalid monotonic clock")
        self._last_time = now
        return now, sample if isinstance(sample, Observation) else Observation()

    def _ack(self, key, phase, reason="", *, packet=None, stop_id=None, publish=True,
             evidence=None):
        result = dict(instance=self.instance, session=key.session, client=key.client,
                      seq=key.seq, phase=phase, reason=reason)
        if packet is not None:
            for field in ("frame", "original_seq", "task_id", "request_id"):
                if field in packet:
                    result[field] = packet[field]
        if stop_id:
            result["stop_id"] = stop_id
        if evidence is not None:
            result.update(evidence)
        elif self.space == "gripper" and self.owner is key:
            result["frame_result"] = "unknown"
        if publish:
            # One private record for both histories. Normal Ack fields are
            # scalars. Malformed packet IDs can be containers, so detach those too.
            stored = result.copy()
            for name in ("frame", "original_seq", "task_id", "request_id"):
                if isinstance(stored.get(name), (list, tuple, dict)):
                    stored[name] = deepcopy(stored[name])
            event = dict(header=self._header(self._last_time, self._last_time), event=stored)
            self._event_seq += 1
            event["header"]["seq"] = self._event_seq
            self._events.append(event)
            if self.space == "gripper" and self.owner is key:
                self._last_grip = stored
        return result

    @writer
    def capture(self):
        """Detached state for presentation. Does not check or extend a lease."""
        now, obs = self._read()
        self._serial += 1
        state = ("stopping" if self.stop else "active" if self._latest or self.action
                 else "starting" if self.owner else "idle")
        reason = ("stop_pending" if self.stop else "busy" if self.owner
                  else obs.refusal(now, "xyz", None, False))
        key = self.owner
        owner = dict(session=key.session if key else None, client=key.client if key else None,
                     seq=key.seq if key else None, space=self.space, state=state)
        return dict(now=now, observation=deepcopy(obs), owner=owner,
                    instance=self.instance, serial=self._serial, reason=reason,
                    stop_id=self.stop.id if self.stop else None,
                    stop_unknown=bool(self.stop and self.stop.unknown),
                    last_grip=deepcopy(self._last_grip), events=deepcopy(list(self._events)))

    @writer
    def occupancy(self):
        """Current cardinalities for offline saturation checks."""
        return dict(live=len(self._issued), clients=len(self._high), receipts=len(self._closed),
                    tasks=len(self._tasks), requests=len(self._requests), queue=len(self._queue),
                    events=len(self._events), latest=int(self._latest is not None),
                    samples=len(self.stop.samples) if self.stop else 0)

    def _header(self, now, stamp):
        known = uint(stamp) and stamp <= now
        return dict(source="Arm", instance=self.instance, seq=self._serial,
                    observed_ns=stamp if known else 0, valid=known,
                    age_ms=(now - stamp) // MS if known else 0)

    @writer
    def events(self):
        return deepcopy(list(self._events))

    @writer
    def latest(self):
        """Detached diagnostic copy of the sole accepted continuous input."""
        return deepcopy(self._latest)

    def _remember_stop(self, key, stop_id):
        # Receipts only support duplicate stop queries. Absence means obsolete,
        # never authorization. _issued uses identity and _high is never pruned.
        if stop_id is not None:
            self._closed[key] = stop_id
            if len(self._closed) > self._receipt_limit:
                self._closed.popitem(last=False)

    def _drop(self, key, stop_id=None):
        self._issued.discard(key)
        self._remember_stop(key, stop_id)
        self._queue = deque(row for row in self._queue if row[0] is not key)

    def _cancel(self, key, reason, packet=None):
        """Priority path, independent of ordinary queue occupancy."""
        if key is not self.owner:
            self._drop(key)
            return self._ack(key, "rejected", "no_active_session", packet=packet)
        if packet is None and self._frame is not None:
            packet = {"frame": self._frame}
            if self._original is not None:
                packet["original_seq"] = self._original
        if not self.stop:
            self._stop_count += 1
            self.stop = Standstill(f"{self.instance}.{self._stop_count}", self._last_time)
            self._latest = self._deadline = None
            for queued, _, _ in tuple(self._queue):
                if queued is not key:
                    self._drop(queued)
            self._queue.clear()
        phase = "unknown" if self.stop.unknown else "canceling"
        if self.action:
            if reason in ("task_timeout", "task_failure"):
                self._tasks[self.action]["failure"] = reason
            self._tasks[self.action].update(phase=phase, reason=reason)
            packet = self._tasks[self.action]
        return self._ack(key, phase, reason, packet=packet, stop_id=self.stop.id)

    @writer
    def disconnect(self, key):
        self._read()
        if key in self._issued:
            return self._cancel(key, "disconnect")
        return self._ack(key, "rejected", "obsolete", publish=False)

    def _finish(self, phase, reason):
        key = self.owner
        stop_id = self.stop.id if self.stop else None
        packet = None
        if self._frame is not None:
            packet = {"frame": self._frame}
            if self._original is not None:
                packet["original_seq"] = self._original
        if self.action:
            packet = self._tasks[self.action]
            packet.update(phase=phase, reason=reason)
        ack = self._ack(key, phase, reason, packet=packet, stop_id=stop_id)
        self._drop(key, stop_id)
        self._last_received = -1
        self.owner = self.space = self.stop = self.action = None
        self._frame = self._original = self._latest = self._deadline = None
        return ack

    def _check(self, now, obs):
        if not self.owner:
            return None
        if self.stop:
            unknown = self.stop.unknown
            if self.stop.observe(now, obs, self.space == "gripper"):
                if self.action and self._tasks[self.action].get("failure"):
                    return self._finish("failed", self._tasks[self.action]["failure"])
                return self._finish("stopped", "standstill_verified")
            if self.stop.unknown and not unknown:
                reason = ("stop_timeout" if now - self.stop.start > Standstill.TIMEOUT_MS * MS
                          else "stop_evidence_full")
                return self._cancel(self.owner, reason)
            return None
        if self._deadline is not None and now >= self._deadline:
            return self._cancel(self.owner, "task_timeout" if self.action else "lease_expired")
        reason = obs.refusal(now, self.space, self.owner.client,
                             self._frame is not None or self.action is not None)
        if reason:
            return self._cancel(self.owner, reason)
        return None

    @writer
    def tick(self):
        return self._check(*self._read())

    @writer
    def submit(self, key, path, data, *, defer=False):
        return self._submit(key, path, data, defer=defer)

    def _submit(self, key, path, data, *, defer=False):
        now, obs = self._read()
        self._check(now, obs)
        path = path.removeprefix(PREFIX)
        p = data
        if (p.get("session") != key.session or p.get("client") != key.client
                or not uint(p.get("seq")) or p["seq"] != key.seq
                or key.instance != self.instance or p.get("instance", key.instance) != self.instance):
            return self._ack(key, "rejected", "wrong_binding", publish=False)
        stop = path == "arm/stop" or (path == "arm/session" and p.get("op") == "release")
        # Stops do not retain the payload and always bypass normal capacity.
        if not stop:
            if not bounded_packet(p):
                if key is self.owner and path in FRAMES:
                    return self._cancel(key, "packet_too_large")
                return self._ack(key, "rejected", "packet_too_large", publish=False)
            p = deepcopy(data)
        if (path in ACTIONS and identifier(p.get("request_id"))
                and p["request_id"] in self._requests):
            signature = (key, path, {k: v for k, v in p.items() if k != "received_ns"})
            if self._requests[p["request_id"]] != signature:
                return self._ack(key, "rejected", "id_conflict", packet=p, publish=False)
            return self._ack(key, self._tasks[p["task_id"]]["phase"], "lookup", packet=p, publish=False)
        if key not in self._issued:
            if stop and self._closed.get(key):
                if self.stop and self.stop.id == self._closed[key]:
                    phase = "unknown" if self.stop.unknown else "canceling"
                    return self._ack(key, phase, "pending", stop_id=self.stop.id, publish=False)
                return self._ack(key, "stopped", "already_stopped",
                                 stop_id=self._closed[key], publish=False)
            return self._ack(key, "rejected", "obsolete", publish=False)
        if stop:
            if path == "arm/stop":
                if p.get("scope") not in ("session", "all"):
                    return self._ack(key, "rejected", "invalid_scope")
                if p["scope"] == "all":
                    if not key.allow_all:
                        return self._ack(key, "rejected", "forbidden")
                    for other in tuple(self._issued):
                        if other is not self.owner:
                            self._drop(other)
                    if self.owner and self.owner is not key:
                        ack = self._cancel(self.owner, "global_stop")
                        self._remember_stop(key, self.stop.id)
                        return self._ack(key, ack["phase"], "global_stop", stop_id=self.stop.id)
            return self._cancel(key, "release")
        if self.stop:
            if self.owner is not key:
                self._drop(key)
            return self._ack(key, "rejected", "stop_pending", packet=p)
        if self.owner is not key and (self.owner or self._high[key.source, key.client] != key.seq):
            self._drop(key)
            return self._ack(key, "rejected", "conflict", packet=p)
        if path in FRAMES:
            return self._input(key, path, p, now)
        if path not in ACTIONS and not (path == "arm/session" and p.get("op") == "begin"):
            return self._ack(key, "rejected", "unsupported")
        if not uint(p.get("received_ns")) or not 0 <= now - p["received_ns"] <= 150 * MS:
            return self._ack(key, "rejected", "expired")
        if defer:
            if len(self._queue) >= self.capacity:
                return self._ack(key, "rejected", "full")
            self._queue.append((key, path, p))
            return self._ack(key, "received", packet=p)
        if path in ACTIONS:
            return self._goal(key, path, p, now, obs)
        space = p.get("space")
        if self.owner:
            if self.space == space and not self.action:
                return self._ack(key, "accepted", "duplicate_begin")
            return self._ack(key, "rejected", "mode_changed")
        if (type(space) is not str or space not in SPACES
                or (space == "joint" and key.source != "Web")):
            return self._ack(key, "rejected", "invalid_space")
        reason = obs.refusal(now, space, key.client, False)
        if reason:
            self._drop(key)
            return self._ack(key, "rejected", reason)
        self.owner, self.space = key, space
        if space == "gripper":
            self._grip_result = None
        self._last_received = p["received_ns"]
        self._deadline = p["received_ns"] + (350 if space == "gripper" else 600) * MS
        return self._ack(key, "accepted")

    @writer
    def pump_one(self):
        if self._queue:
            return self._submit(*self._queue.popleft())
        return self._check(*self._read())

    def _input(self, key, path, p, now):
        if self.owner is not key or self.action or key.source == "Task":
            return self._ack(key, "rejected", "no_session", packet=p)
        frame, stamp = p.get("frame"), p.get("received_ns")
        original = p.get("original_seq")
        grip = self.space == "gripper"
        valid = (uint(frame) and (self._frame is None or frame > self._frame)
                 and uint(stamp) and 0 <= now - stamp <= (250 if grip else 150) * MS
                 and stamp >= self._last_received)
        if original is not None or self._original is not None:
            valid = valid and uint(original) and (self._original is None or original > self._original)
        if not valid:
            return self._cancel(key, "invalid_or_old_frame", p)
        if path == "arm/heartbeat":
            if grip or not self._latest or self._latest.get("vector_input", True):
                return self._ack(key, "rejected", "heartbeat_without_button", packet=p)
        elif path == "arm/jog" and self.space in ("xyz", "rpy"):
            axes = p.get("axes")
            if (p.get("space") != self.space or not vector(axes, 3)
                    or not all(abs(x) <= 1 for x in axes)
                    or not valid_speed(p, "speed_mm_s", 60)
                    or not valid_speed(p, "speed_deg_s", 20)):
                return self._cancel(key, "invalid_vector", p)
            if not any(axes) and not self._latest:
                return self._ack(key, "rejected", "neutral_start", packet=p)
            _, p["axes"], _ = vector_command(dict(joystick_space=self.space,
                                                  joystick_axes=axes, joystick_frame=frame))
            if key.fixed_button and (sum(abs(x) for x in axes) != 1
                                     or sum(x != 0 for x in axes) != 1
                                     or self._latest and self._latest["axes"] != p["axes"]):
                return self._cancel(key, "button_direction_changed", p)
            p["vector_input"] = not key.fixed_button
        elif path == "arm/joint_jog" and self.space == "joint":
            if (p.get("joint_name") not in JOINTS or type(p.get("direction")) is not int
                    or p["direction"] not in (-1, 1) or not valid_speed(p, "speed_deg_s", 20)
                    or self._latest and any(p[k] != self._latest[k]
                                            for k in ("direction", "joint_name"))):
                return self._cancel(key, "invalid_joint", p)
            p["vector_input"] = False
        elif path == "gripper/velocity" and grip:
            v, lead = p.get("velocity_mm_s"), p.get("lead_mm")
            if not finite(v) or abs(v) > 20 or not finite(lead) or not .1 <= lead <= 5:
                return self._cancel(key, "invalid_grip", p)
            if v == 0:
                self._frame, self._original = frame, original
                return self._cancel(key, "gripper_release", p)
        else:
            return self._cancel(key, "wrong_mode", p)
        self._last_received = stamp
        self._frame, self._original = frame, original
        if path != "arm/heartbeat":
            self._latest = p
        self._deadline = stamp + (350 if grip else 600) * MS
        if grip:
            self._grip_result = None
            return self._ack(key, "accepted", "awaiting_frame_evidence", packet=p)
        return self._ack(key, "running", packet=p)

    @writer
    def confirm_grip(self, key, frame, result, observed_ns):
        """Trusted harness result, not a request. Never extend a lease from feedback.

        Superseded frames remain unconfirmed. Session ack, enabling, applied
        setpoint, contact and verified standstill are distinct observations.
        """
        now, obs = self._read()
        self._check(now, obs)
        if (key is not self.owner or self.space != "gripper" or self.action or self.stop
                or not uint(frame) or frame != self._frame or self._latest is None
                or result not in ("enabling", "streaming", "holding", "failed")
                or not uint(observed_ns) or not self._last_received <= observed_ns <= now
                or observed_ns <= self._last_grip_evidence_ns
                or not obs.grip_fresh(now) or obs.grip_ns < observed_ns
                or obs.stream_owner != key.client or type(obs.holding) is not bool):
            return None
        previous = self._grip_result
        if previous and (previous["frame_result"] != "enabling" or result == "enabling"
                         or observed_ns <= previous["result_observed_ns"]):
            return None
        if result == "failed":
            return self._cancel(key, "gripper_failed", self._latest)
        if result == "streaming" and (obs.gripper_enabled is not True or obs.gripper_busy is not True):
            return None
        self._last_grip_evidence_ns = observed_ns
        self._grip_result = dict(frame_result=result, result_observed_ns=observed_ns,
                                 grasp_holding=obs.holding)
        phase = "accepted" if result == "enabling" else "running"
        return self._ack(key, phase, packet=self._latest, evidence=self._grip_result)

    def _goal(self, key, path, p, now, obs):
        task, request = p.get("task_id"), p.get("request_id")
        if not identifier(task) or not identifier(request) or key.source == "G11":
            return self._ack(key, "rejected", "invalid_task")
        signature = (key, path, {k: v for k, v in p.items() if k != "received_ns"})
        if self.owner or task in self._tasks:
            return self._ack(key, "rejected", "busy_or_duplicate", packet=p)
        if path == "arm/move_to_pose":
            space = "xyz"
            pose = p.get("target")
            valid = (key.source == "Task" and isinstance(pose, dict)
                     and pose.get("frame_id") == "base_link"
                     and vector(pose.get("position_m"), 3) and vector(pose.get("orientation_xyzw"), 4)
                     and math.isclose(math.hypot(*pose["orientation_xyzw"]), 1, abs_tol=1e-6)
                     and valid_speed(p, "speed_mm_s", 60) and valid_speed(p, "speed_deg_s", 20))
        else:
            space = "gripper"
            width = p.get("width_mm")
            valid = (finite(width) and 0 <= width <= 100 and valid_speed(p, "force_n", 3)
                     and finite(obs.width_mm) and abs(width - obs.width_mm) <= 5)
        reason = obs.refusal(now, space, key.client, False)
        if not valid or reason:
            return self._ack(key, "rejected", reason or "invalid_goal", packet=p)
        # task_id and request_id form a permanent one-to-one ledger in this
        # instance. Lookups and cancels remain available when admission closes.
        if len(self._tasks) >= self._task_limit:
            return self._ack(key, "rejected", "task_history_full", packet=p)
        self._requests[request] = signature
        self._tasks[task] = dict(task_id=task, request_id=request, phase="accepted", reason="")
        self.owner, self.space, self.action = key, space, task
        self._deadline = p["received_ns"] + self.action_budget_ms * MS
        return self._ack(key, "accepted", packet=p)

    @writer
    def task_status(self, task):
        return deepcopy(self._tasks.get(task))

    @writer
    def callback(self, key, task, phase, *, verified=False):
        """Synthetic feedback only. A late result can never retire a stop."""
        now, obs = self._read()
        self._check(now, obs)
        if key is not self.owner or task != self.action or not task or self.stop:
            return None
        if phase == "running":
            self._tasks[task]["phase"] = phase
            return self._ack(key, phase, packet=self._tasks[task])
        if phase == "succeeded" and verified is True and self._tasks[task]["phase"] == "running":
            if (obs.refusal(now, self.space, key.client, False)
                    or self.space == "gripper" and obs.gripper_busy is not False):
                return None
            return self._finish(phase, "simulated_verification")
        if phase == "failed":
            return self._cancel(key, "task_failure")
        return None


def valid_speed(p, name, ceiling):
    return finite(p.get(name)) and 0 < p[name] <= ceiling
