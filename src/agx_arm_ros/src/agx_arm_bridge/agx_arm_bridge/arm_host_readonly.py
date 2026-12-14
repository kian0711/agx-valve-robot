"""Optional, in-process Arm host reader. No ROS import, polling or command API.

Only a trusted host may supply detached arm_state.snapshot data and source
evidence. No network decoder or status consumer may construct these inputs.
Use one instance per authenticated producer epoch on the single writer thread.
"""
from dataclasses import dataclass, replace
from threading import current_thread

from .arm_decision import identifier
from .offline_arm import SimArm, oldest
from .offline_feedback import JOINTS, MS, Observation, finite, fresh, uint, vector
from .offline_fixtures import display_records


@dataclass(frozen=True)
class SourceEvidence:
    """Independent producer evidence. All times are original Jetson monotonic ns.

    motor_ns is in canonical joint1..7 order. host_ns covers the oldest
    underlying host activity, boot, Servo, action and stream observation.
    admission_ns covers the original policy checks, including the stop latch.
    Unknown evidence stays absent. Never use callback, packet or display time.
    """
    joint_names: tuple = ()
    tcp_frame: str | None = None
    raw_error: int | None = None
    joints_ns: int | None = None
    motor_ns: tuple = ()
    tcp_ns: int | None = None
    status_ns: int | None = None
    grip_ns: int | None = None
    host_ns: int | None = None
    chassis_ns: int | None = None
    supervision_ns: int | None = None
    admission_ns: int | None = None
    chassis_clear: bool | None = None
    supervised: bool | None = None
    legacy_ok: bool | None = None

    def stamps(self):
        motors = self.motor_ns if type(self.motor_ns) is tuple and len(self.motor_ns) == 7 else (None,) * 7
        return (self.joints_ns, *motors, self.tcp_ns, self.status_ns, self.grip_ns,
                self.host_ns, self.chassis_ns, self.supervision_ns, self.admission_ns)


def mapping(value):
    return value if type(value) is dict else {}


def flag(value):
    return value if type(value) is bool else None


def code(value):
    return value if uint(value) and value < 256 else None


def fault_code(value):
    return value if type(value) is int and -(2**63) <= value < 2**63 else None


def fault_bits(status, field):
    bits = getattr(status, field, None)
    if isinstance(bits, (tuple, list)) and len(bits) == 7 and all(type(x) is bool for x in bits):
        return any(bits)
    return None


def numbers(values, size):
    return tuple(values) if vector(values, size) and all(
        type(x) is float or x.bit_length() <= 63 for x in values) else ()


def joint_data(telemetry, names):
    # Bridge.pump zips positions to names but emits velocities in original
    # JointState order. JSON key order is not velocity evidence.
    joints = mapping(telemetry.get("joints"))
    position = numbers([joints.get(k) for k in JOINTS], 7)
    if (type(names) is not tuple or len(names) not in (7, 8)
            or not all(identifier(n) for n in names) or len(set(names)) != len(names)
            or set(names) != set(joints) or set(names) - {"gripper"} != set(JOINTS)):
        return position, ()
    velocity = numbers(telemetry.get("velocity"), len(names))
    if not velocity:
        return position, ()
    by_name = dict(zip(names, velocity))
    return position, tuple(by_name[k] for k in JOINTS)


def session_fields(full):
    session = mapping(full.get("jog_session"))
    state = session.get("state")
    if state not in ("idle", "starting", "active", "stopping"):
        state = "unknown"
    client, seq, space = (session.get(k) for k in ("client", "seq", "space"))
    # The legacy projection carries no authenticated session ID.
    return dict(session=None, client=client if identifier(client) else None,
                seq=seq if uint(seq) else None,
                space=space if space in ("xyz", "rpy", "joint", "gripper") else None,
                state=state)


def decode(full, status, proof):
    """Consume Bridge.pump telemetry, full arm_state and AgxArmStatus attributes."""
    t = mapping(full.get("telemetry"))
    g = mapping(t.get("gripper"))
    session = session_fields(full)
    pending = flag(t.get("stop_pending"))
    stop = pending is True or session["state"] == "stopping"
    busy = None if "busy" not in t else t["busy"] is not None
    position, velocity = joint_data(t, proof.joint_names)
    mode = code(getattr(status, "ctrl_mode", None))
    reported = code(getattr(status, "arm_status", None))
    arm_status = reported or code(t.get("arm_status"))
    comm = fault_bits(status, "communication_status_joint")
    limits = fault_bits(status, "joint_angle_limit")
    # The current publisher fills bit arrays but does not assign err_status.
    # Preserve reported faults. A default zero alone cannot attest health.
    errors = (fault_code(proof.raw_error), fault_code(getattr(status, "err_status", None)),
              fault_code(t.get("error")))
    error = next((value for value in errors if value), 0 if errors == (0, 0, 0) else None)
    valid_status = (mode is not None and mode == code(full.get("control_mode"))
                    and full.get("control_mode_fresh") is True
                    and reported is not None and reported == code(t.get("arm_status")))
    stream = g.get("stream_owner")
    stream_known = "stream_owner" in g and (stream is None or identifier(stream))
    stream_error = g.get("stream_error")
    grip_known = (full.get("gripper_installed") is True and g.get("fresh") is True
                  and stream_known and type(stream_error) is str and len(stream_error) <= 512
                  and all(type(g.get(k)) is bool for k in
                          ("enabled", "fault", "stall_protected", "busy", "grasp_holding")))
    width = g.get("width_mm")
    holding, teach = flag(t.get("holding")), flag(full.get("teach_active"))
    teach_pending = flag(full.get("teach_pending"))
    saved = flag(mapping(full.get("saved_pose")).get("active"))
    boot = flag(mapping(full.get("boot_home")).get("ready"))
    servo = flag(full.get("servo_driver_active"))
    controller = flag(t.get("controller_active"))
    host_known = (None not in (pending, busy, holding, teach, teach_pending, saved, boot,
                              servo, controller, comm, limits, error)
                  and type(full.get("jog_ready")) is bool and session["state"] == "idle"
                  and all(mapping(full.get("jog_session")).get(k, False) is None
                          for k in ("client", "seq", "space")))
    gates = (flag(proof.chassis_clear), flag(proof.supervised), flag(proof.legacy_ok))
    clear = (host_known and pending is False and all(x is False for x in
             (busy, holding, teach, teach_pending, saved, limits, servo, controller))
             and full.get("jog_ready") is True and g.get("busy") is False
             and g.get("fault") is False and g.get("stall_protected") is False
             and stream is None and stream_error == "")
    joint_stamp = oldest(*proof.stamps()[:8]) if t.get("fresh") is True else None
    guard = oldest(proof.host_ns, proof.admission_ns, proof.chassis_ns, proof.supervision_ns)
    obs = Observation(
        joints_ns=joint_stamp, position=position, velocity=velocity,
        tcp_ns=proof.tcp_ns if proof.tcp_frame == "base_link" else None,
        xyz=numbers(t.get("p"), 3), xyzw=numbers(t.get("q"), 4),
        status_ns=proof.status_ns if valid_status else None, mode=mode, arm_status=arm_status,
        comm_fault=comm, error=error, boot_ready=boot, servo_active=servo, controller_active=controller,
        guard_ns=guard if host_known and None not in gates else None,
        chassis_clear=gates[0], supervised=gates[1], legacy_ok=gates[2] if clear else False,
        grip_ns=proof.grip_ns if grip_known else None,
        width_mm=width if finite(width) and 0 <= width <= 100 else None,
        arm_busy=busy, arm_holding=holding, teach_active=teach, teach_pending=teach_pending,
        saved_pose_active=saved, gripper_enabled=flag(g.get("enabled")),
        gripper_fault=flag(g.get("fault")), stall_protected=flag(g.get("stall_protected")),
        gripper_busy=flag(g.get("busy")), holding=flag(g.get("grasp_holding")),
        stream_owner=stream if stream_known else None,
        stream_error=stream_error if type(stream_error) is str and len(stream_error) <= 512 else None)
    return obs, session, stop, pending is None or stop or session["state"] == "unknown"


class ReadOnlyArmHost:
    """Host-only ingestion. read_input is the ArmDecisionCore input callable.

    ingest returns evidence completeness, never admission. Every failed
    ingestion invalidates prior evidence. close permanently retires this epoch.
    """

    def __init__(self, clock_ns, instance):
        if not identifier(instance):
            raise ValueError("producer instance required")
        self._thread = current_thread()
        self._clock = clock_ns
        self._instance = instance
        self._last = self._seq = -1
        self._high = [0] * len(SourceEvidence().stamps())
        self._closed = self._stop_latched = False
        self._invalidate("no_sample")
        self._projection = SimArm(self._now, lambda: self._obs)

    def _invalidate(self, reason):
        self._obs = Observation()
        self._session = session_fields({})
        self._stop, self._unknown = self._stop_latched, True
        self._frame = ""
        self.issue = reason

    def _now(self):
        if current_thread() is not self._thread:
            raise RuntimeError("single writer required")
        now = self._clock()
        if not uint(now) or now < self._last:
            self._closed = True
            self._invalidate("clock_fault")
            raise ValueError("invalid monotonic clock")
        self._last = now
        return now

    def close(self):
        self._now()
        self._closed = True
        self._invalidate("closed")

    def ingest(self, instance, seq, full, *, status=None, evidence=None):
        now = self._now()
        self._invalidate("closed" if self._closed else "wrong_instance")
        if self._closed or instance != self._instance:
            return False
        if not uint(seq) or seq <= self._seq:
            self.issue = "out_of_order"
            return False
        self._seq = seq
        proof = evidence if type(evidence) is SourceEvidence else SourceEvidence()
        stamps = proof.stamps()
        for i, stamp in enumerate(stamps):
            if stamp is not None and (not uint(stamp) or stamp > now or stamp <= self._high[i]):
                self.issue = "invalid_or_replayed_time"
                return False
        for i, stamp in enumerate(stamps):
            if stamp is not None:
                self._high[i] = stamp
        self._obs, self._session, self._stop, self._unknown = decode(mapping(full), status, proof)
        # Legacy snapshots cannot prove closure of a particular stop. A
        # later idle projection alone must not clear an observed stop.
        self._stop_latched |= self._stop
        if self._stop_latched:
            self._stop = self._unknown = True
            self._obs = replace(self._obs, legacy_ok=False)
        self._frame = "base_link" if proof.tcp_frame == "base_link" else ""
        self.issue = "" if self._complete(now) else "unknown_or_stale"
        return not self.issue

    def _complete(self, now):
        o = self._obs
        return (fresh(o.guard_ns, now, 200) and o.arm_fresh(now) and o.grip_fresh(now))

    def read_input(self):
        now = self._now()
        if not self._complete(now):
            # No reuse of a partial sample even for an already-bound core.
            return now, replace(self._obs, guard_ns=None, legacy_ok=None)
        return now, self._obs

    def snapshot(self):
        """Project three topics without inventing an owner, result or stop receipt."""
        view = self._projection.snapshot()
        now = self._last
        state, grip = view["arm/state"], view["gripper/state"]
        feedback = view["arm/feedback"]
        feedback["tcp"]["frame_id"] = self._frame
        for item in (state, grip, feedback):
            item["header"]["instance"] = self._instance
            item["header"]["age_ms"] = min(item["header"]["age_ms"], 2**32 - 1)
        complete = self._complete(now)
        state.update(owner=dict(self._session), session_state=self._session["state"],
                     stop_pending=self._stop, stop_unknown=self._unknown)
        if not complete:
            state.update(ready=False, reason=self.issue or "unknown_or_stale")
            state["header"]["valid"] = False
        # The gripper projection includes host activity and admission fields.
        stamp = oldest(self._obs.grip_ns, self._obs.guard_ns)
        grip["header"].update(valid=complete, observed_ns=stamp or 0,
                              age_ms=min(2**32 - 1, (now - stamp) // MS) if stamp else 0)
        return {path: view[path] for path in ("arm/state", "arm/feedback", "gripper/state")}

    def records(self):
        return display_records({**self.snapshot(), "arm/events": []})
