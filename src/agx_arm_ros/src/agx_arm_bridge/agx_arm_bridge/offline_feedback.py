"""Read-only inputs for the offline Arm model. Never import a hardware node here."""
from dataclasses import dataclass
import math

MS = 1_000_000
JOINTS = tuple(f"joint{i}" for i in range(1, 8))


def uint(x):
    return type(x) is int and 0 <= x < 2**64


def finite(x):
    return type(x) in (float, int) and abs(x) < math.inf


def vector(x, length):
    return isinstance(x, (tuple, list)) and len(x) == length and all(map(finite, x))


def fresh(stamp, now, ms):
    return uint(stamp) and 0 <= now - stamp < ms * MS


@dataclass(frozen=True)
class Observation:
    """Trusted fixture input only. Every missing safety decision fails closed.

    legacy_ok is the verdict of existing motion/teach/limit/boot policy in
    replay. It cannot be set by a session packet. No motion is ever executed.
    """
    joints_ns: int | None = None
    status_ns: int | None = None
    tcp_ns: int | None = None
    grip_ns: int | None = None
    guard_ns: int | None = None
    chassis_clear: bool | None = None
    supervised: bool | None = None
    legacy_ok: bool | None = None
    boot_ready: bool | None = None
    mode: int | None = None
    error: int | None = None
    arm_status: int | None = None
    comm_fault: bool | None = None
    position: tuple = ()
    velocity: tuple = ()
    xyz: tuple = ()
    xyzw: tuple = ()
    servo_active: bool | None = None
    controller_active: bool | None = None
    width_mm: float | None = None
    arm_busy: bool | None = None
    arm_holding: bool | None = None
    teach_active: bool | None = None
    teach_pending: bool | None = None
    saved_pose_active: bool | None = None
    gripper_enabled: bool | None = None
    gripper_fault: bool | None = None
    stall_protected: bool | None = None
    gripper_busy: bool | None = None
    stream_owner: str | None = None
    holding: bool | None = None
    stream_error: str | None = None
    # A receipt is correlated with one stop, never carried across operations.
    closed_stop_id: str | None = None
    closures_ok: bool | None = None

    def arm_fresh(self, now):
        return (all(fresh(t, now, 800) for t in
                    (self.status_ns, self.tcp_ns, self.joints_ns))
                and vector(self.position, 7) and vector(self.velocity, 7)
                and vector(self.xyz, 3) and vector(self.xyzw, 4)
                and math.isclose(math.hypot(*self.xyzw), 1, abs_tol=1e-6))

    def healthy(self):
        return (uint(self.error) and self.error == 0
                and uint(self.arm_status) and self.arm_status == 0
                and self.comm_fault is False)

    def grip_fresh(self, now):
        return (fresh(self.grip_ns, now, 800) and finite(self.width_mm)
                and 0 <= self.width_mm <= 100)

    def refusal(self, now, space, client, running):
        if not fresh(self.guard_ns, now, 200) or self.chassis_clear is not True:
            return "interlock_unknown_or_blocked"
        if self.supervised is not True:
            return "supervision_unavailable"
        if self.boot_ready is not True or self.legacy_ok is not True:
            return "admission_denied"
        if not self.arm_fresh(now) or not self.healthy():
            return "feedback_invalid"
        if not uint(self.mode) or self.mode != 1:
            return "mode_invalid"
        if type(self.servo_active) is not bool or type(self.controller_active) is not bool:
            return "activity_unknown"
        if not running or space == "gripper":
            if (self.servo_active is not False or self.controller_active is not False
                    or max(map(abs, self.velocity)) > .1):
                return "arm_busy"
        if space == "gripper":
            if any(flag is not False for flag in (self.arm_busy, self.arm_holding, self.teach_active,
                                                   self.teach_pending, self.saved_pose_active)):
                return "gripper_interlock"
            if (not self.grip_fresh(now) or self.gripper_enabled is not True
                    or self.gripper_fault is not False or self.stall_protected is not False
                    or self.stream_error != "" or self.stream_owner not in (None, client)
                    or type(self.holding) is not bool or type(self.gripper_busy) is not bool
                    or (self.gripper_busy and not (running and self.stream_owner == client))):
                return "gripper_unavailable"
        return ""


class Standstill:
    """Mirror ContinuousJog windows, counting distinct measured timestamps only."""

    MAX_SAMPLES = 2048
    TIMEOUT_MS = 1500

    def __init__(self, stop_id, start):
        self.id = stop_id
        self.start = start
        self.samples = []
        self.unknown = False

    @staticmethod
    def stable(samples, count, duration_ms):
        return (len(samples) >= count
                and samples[-1][0] - samples[0][0] >= duration_ms * MS
                and all(max(axis) - min(axis) <= .0005
                        for axis in zip(*(s[1] for s in samples))))

    def observe(self, now, obs, gripper):
        if now - self.start > self.TIMEOUT_MS * MS:
            self.unknown = True
        if self.unknown:
            return False
        valid = (obs.closed_stop_id == self.id and obs.closures_ok is True
                 and obs.controller_active is False and obs.servo_active is False
                 and obs.healthy() and fresh(obs.status_ns, now, 200)
                 and obs.status_ns > self.start
                 and fresh(obs.joints_ns, now, 200) and obs.joints_ns > self.start
                 and vector(obs.position, 7) and vector(obs.velocity, 7)
                 and max(map(abs, obs.velocity)) < .1)
        if gripper:
            valid = (valid and obs.grip_fresh(now) and obs.grip_ns > self.start
                     and obs.gripper_busy is False and obs.gripper_fault is False)
        if not valid:
            self.samples.clear()
            return False
        if self.samples and obs.joints_ns < self.samples[-1][0]:
            self.samples.clear()
            return False
        if self.samples and obs.joints_ns - self.samples[-1][0] >= 200 * MS:
            self.samples.clear()
        if not self.samples or obs.joints_ns > self.samples[-1][0]:
            # Never evict unstable evidence to make a window appear stable.
            if len(self.samples) >= self.MAX_SAMPLES:
                self.unknown = True
                return False
            self.samples.append((obs.joints_ns, tuple(obs.position), max(map(abs, obs.velocity))))
        quiet = [s for s in self.samples if s[0] >= now - 400 * MS]
        return ((self.stable(quiet, 4, 300) and all(s[2] < .01 for s in quiet))
                or self.stable(self.samples, 10, 1000))
