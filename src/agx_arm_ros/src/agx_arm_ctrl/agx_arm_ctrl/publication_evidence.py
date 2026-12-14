"""Optional Nero publication diagnostics. CAN RX times are never sample times."""
from dataclasses import dataclass
import math
from uuid import uuid4


@dataclass(frozen=True)
class StatusFields:
    ctrl_mode: int
    arm_status: int
    err_status: int  # original ROS scalar, not the SDK fault word
    communication_status_joint: tuple
    joint_angle_limit: tuple


@dataclass(frozen=True)
class PublishedEvidence:
    """One publication pass, not a synchronized device sample."""
    instance: str
    seq: int
    raw_error: int | None
    bits_match: bool | None
    status: StatusFields | None
    joint_names: tuple
    joint_aggregate_rx_s: float | None
    motor_rx_s: tuple
    flange_aggregate_rx_s: float | None
    status_rx_s: float | None
    gripper_rx_s: float | None
    nonadvancing: tuple


def rx_time(sample):
    value = getattr(sample, "timestamp", None)
    return value if type(value) is float and math.isfinite(value) and value > 0 else None


def fault_word(sample):
    word = getattr(sample.msg, "err_code", None)
    return word if type(word) is int and 0 <= word <= 65535 else None


def consistent(word, status):
    comm, limit = status.communication_status_joint, status.joint_angle_limit
    if (word is None or len(comm) != 7 or len(limit) != 7
            or any(type(bit) is not bool for bit in comm + limit)):
        return None
    # Compare only the SDK-defined flags. Never reconstruct bits 7 and 15.
    return all(bit == bool(word & (1 << (i + offset)))
               for offset, flags in ((0, comm), (8, limit))
               for i, bit in enumerate(flags))


class PublicationEvidence:
    """Owned by the existing publisher thread. No subscribers or external callbacks.

    Readers may take a single immutable latest reference. Missing or interrupted
    passes never inherit previous fields. Only enable this on Nero.
    """

    def __init__(self):
        self.instance = uuid4().hex
        self.latest = None
        self._seq = 0
        self._high = {}
        self._retired = False
        self._open = False
        self.failures = 0

    def retire(self):
        self.latest = None
        self._open = False
        self._retired = True

    def begin(self):
        self.latest = None
        self._open = not self._retired
        self._seq += 1
        self._times = {}
        self._names = ()
        self._status = self._word = self._match = None

    def observe(self, source, sample, message=None):
        if not self._open:
            return
        try:
            self._times[source] = rx_time(sample)
            if source == "joints":
                self._names = tuple(message.name)
            elif source == "status":
                self._status = StatusFields(
                    message.ctrl_mode, message.arm_status, message.err_status,
                    tuple(message.communication_status_joint), tuple(message.joint_angle_limit))
                self._word = fault_word(sample)
                self._match = consistent(self._word, self._status)
        except Exception:
            # Diagnostic failure must not interrupt the original publisher.
            self.failures += 1
            self._open = False

    def finish(self):
        if not self._open:
            return
        self._open = False
        try:
            times = self._times
            repeated = []
            for key in ("joints", 1, 2, 3, 4, 5, 6, 7, "flange", "status", "gripper"):
                stamp = times.get(key)
                if stamp is None:
                    continue
                if stamp <= self._high.get(key, 0):
                    repeated.append(key)
                else:
                    self._high[key] = stamp
            self.latest = PublishedEvidence(
                self.instance, self._seq, self._word, self._match, self._status,
                self._names, times.get("joints"), tuple(times.get(i) for i in range(1, 8)),
                times.get("flange"), times.get("status"), times.get("gripper"), tuple(repeated))
        except Exception:
            self.failures += 1
            self.latest = None
