"""Best-effort diagnostic timestamps; never participate in motion decisions."""
import json
import time


def trace_stop(node, event, **fields):
    """Log server wall/monotonic clocks without allowing logger errors to block stop."""
    try:
        record = {"event": event, "wall_ns": time.time_ns(),
                  "monotonic_ns": time.monotonic_ns(), "clock": "server",
                  "seq": getattr(node, "hold_seq", None)}
        record.update(fields)
        node.get_logger().info("STOP_CHAIN " + json.dumps(record, ensure_ascii=False, allow_nan=False))
        return record
    except Exception:
        return None


def trace_ack(node, future, event, seq):
    """A service acknowledgement is not evidence of physical standstill."""
    def done(result):
        try:
            response = result.result()
            trace_stop(node, event, seq=seq, success=bool(getattr(response, "success", True)))
        except Exception:
            trace_stop(node, event, seq=seq, success=False)
    try:
        future.add_done_callback(done)
    except Exception:
        pass


def stamp_target(diagnostics, node=None):
    """Record SDK call return time, not a physical CAN frame or motor-stop time."""
    try:
        if node is not None and diagnostics.get("sdk_frames", 0) == 0:
            trace_stop(node, "driver_execution_started", session_started_at=diagnostics.get("started_at"))
        diagnostics["last_sdk_target_wall_ns"] = time.time_ns()
        diagnostics["last_sdk_target_monotonic_ns"] = time.monotonic_ns()
    except Exception:
        pass
