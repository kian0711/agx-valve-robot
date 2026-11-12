"""Bounded, sampled diagnostics for readiness checks; no control decisions."""
import json
import math
import time
import traceback
import os
import functools
import threading
_LOCK = threading.RLock()
from pathlib import Path

_STREAM_ID = str(os.getpid()) + "-" + str(time.monotonic_ns())

TRACE_EVERY = 50


def _stamp(message):
    header = getattr(message, "header", None)
    stamp = getattr(header, "stamp", None)
    return None if stamp is None else {"sec": stamp.sec, "nanosec": stamp.nanosec}


def _record_snapshot_exception(node, exc, logger):
    """Preserve reason and full traceback on first/every 50th matching exception."""
    try:
        now = time.monotonic()
        kind = type(exc).__name__
        reason = str(exc)
        counts = getattr(node, "_snapshot_exception_counts", None)
        if counts is None:
            counts = node._snapshot_exception_counts = {}
        total = getattr(node, "_snapshot_event_total", 0) + 1
        node._snapshot_event_total = total
        tail = traceback.extract_tb(exc.__traceback__)[-1] if exc.__traceback__ else None
        location = None if tail is None else {
            "file": "/".join(Path(tail.filename).parts[-2:]),
            "function": tail.name, "line": tail.lineno}
        stage = ("decelerating" if getattr(node, "stop_verifying", False) else
                 "executing" if getattr(node, "continuous_active", False) or
                 getattr(node, "arm_action_active", False) or getattr(node, "busy", None) == "executing"
                 else "idle")
        key = (kind, reason)
        if key not in counts and len(counts) >= 32:
            counts.pop(next(iter(counts)))
        count = counts[key] = counts.get(key, 0) + 1
        fields = {"exception_type": kind, "exception_module": type(exc).__module__, "reason": reason, "count": count,
                  "phase": "readiness", "trace_every": TRACE_EVERY,
                  "stream_id": _STREAM_ID, "event_id": total,
                  "location": location, "action_stage": stage,
                  "category": "readiness_rejection" if isinstance(exc, ValueError) else "unexpected_exception",
                  "wall_ns": time.time_ns(), "monotonic_s": now,
                  "effector_type": getattr(node, "effector_type", None)}
        for topic, attr in (("feedback/joint_states", "joints"),
                            ("feedback/tcp_pose", "tcp"),
                            ("feedback/arm_status", "status")):
            msg = getattr(node, attr, None)
            received = getattr(node, attr + "_at", None)
            fields[topic] = {"is_none": msg is None,
                             "received_monotonic_s": received,
                             "age_s": now - received if received is not None else None,
                             "header_stamp": _stamp(msg)}
        joints = getattr(node, "joints", None)
        def numeric(values):
            return [v if isinstance(v, (int, float)) and math.isfinite(v) else str(v)
                    for v in list(values)[:16]]
        fields["joint_positions"] = numeric(getattr(joints, "position", []))
        fields["joint_velocities"] = numeric(getattr(joints, "velocity", []))
        status = getattr(node, "status", None)
        fields["arm_status"] = getattr(status, "arm_status", None)
        fields["err_status"] = getattr(status, "err_status", None)
        for name in ("stop_verifying", "teach_active", "teach_pending",
                     "planning_sync_pending", "reseed_required", "arm_action_active",
                     "saved_pose_active", "recovery_active"):
            fields[name] = bool(getattr(node, name, False))
        node._snapshot_last_diagnostic = fields
        event = {k: fields[k] for k in ("stream_id", "event_id", "wall_ns", "monotonic_s",
                 "exception_type", "exception_module", "reason", "location", "action_stage", "effector_type")}
        event["trace_required"] = count == 1 or count % TRACE_EVERY == 0
        logger.error("SNAPSHOT_EVENT " + json.dumps(event, ensure_ascii=False))
        if count == 1 or count % TRACE_EVERY == 0:
            # ValueError is the existing readiness rejection contract. It still
            # disables operation; reporting it as a rejection does not bypass it.
            # Keep the always-visible safety channel even in debug/fatal mode.
            logger.error("SNAPSHOT_DIAGNOSTIC " + json.dumps(fields, ensure_ascii=False)
                   + "\n" + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except Exception:
        node._snapshot_evidence_failed = True
        # A diagnostics failure must neither grant readiness nor break snapshot.
        try:
            logger.error("SNAPSHOT_DIAGNOSTIC logging failed; original exception="
                         + type(exc).__name__ + ": " + str(exc) + "\n"
                         + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
        except Exception:
            pass


def log_snapshot_exception(node, exc, logger):
    """Serialize diagnostic counters only; never alter a control state."""
    with _LOCK:
        _record_snapshot_exception(node, exc, logger)


def checkpoint(node):
    """Expose an atomic counter boundary for journal loss detection."""
    with _LOCK:
        return {"stream_id": _STREAM_ID, "event_total": getattr(node, "_snapshot_event_total", 0),
                "recording_failed": bool(getattr(node, "_snapshot_evidence_failed", False)),
                "stop_fault_reported": bool(getattr(node, "stop_fault_reported", False)),
                "wall_ns": time.time_ns(), "monotonic_s": time.monotonic()}


def snapshot_boundary(function):
    """Record uncaught snapshot errors too; retain the original error behavior."""
    @functools.wraps(function)
    def wrapped(node, *args, **kwargs):
        logger = function.__globals__["_safety_logger"]
        try:
            result = function(node, *args, **kwargs)
            result["snapshot_diagnostics"] = checkpoint(node)
            return result
        except Exception as exc:
            log_snapshot_exception(node, exc, logger)
            raise
    return wrapped
