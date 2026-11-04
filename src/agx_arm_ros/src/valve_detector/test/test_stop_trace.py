"""Offline stop diagnostics must not alter control or hide logging failures."""
import json
from types import SimpleNamespace
from concurrent.futures import Future
from agx_studio_common.stop_trace import trace_stop, trace_ack


def test_trace_clocks_and_service_ack():
    lines = []
    node = SimpleNamespace(hold_seq=8, get_logger=lambda: SimpleNamespace(info=lines.append))
    record = trace_stop(node, "bridge_stop_dispatch")
    assert record["wall_ns"] > 0 and record["monotonic_ns"] > 0
    assert record["seq"] == 8
    f = Future()
    trace_ack(node, f, "servo_pause_ack", 8)
    assert len(lines) == 1
    f.set_result(SimpleNamespace(success=True))
    assert json.loads(lines[-1].split(" ", 1)[1])["success"] is True
    assert "standstill" not in lines[-1]


def test_failed_logger_and_failed_future_are_nonfatal():
    def broken(*args):
        raise RuntimeError("logger unavailable")
    node = SimpleNamespace(get_logger=broken)
    assert trace_stop(node, "driver_gate_closed") is None
    f = Future()
    trace_ack(node, f, "servo_pause_ack", 4)
    f.set_exception(RuntimeError("pause unavailable"))
    trace_ack(node, object(), "servo_pause_ack", 4)


def test_browser_retries_keep_original_release_timestamp():
    from pathlib import Path
    text = (Path(__file__).parents[2] / "agx_studio_web/static/arm_ui-1.html").read_text()
    release = text.split("function releaseArm()", 1)[1].split("function bindHoldButton", 1)[0]
    assert release.count("Date.now()") == 1
    assert release.count("sendRelease(seq,releaseWallMs)") == 3
    assert "release_wall_ms:releaseWallMs" in text
