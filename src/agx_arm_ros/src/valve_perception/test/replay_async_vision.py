"""Run under the entry lease like replay_vision.py with a scratch build-lib argument.

15 Hz generated RGB8 + 16UC1 messages, real wall clock, synthetic scheduled arrival
times. Only colour comes from two static JPEGs and their motor crops. A query
sample spans a call on the owner thread, not transport or scheduler latency.
"""
import hashlib
import math
from pathlib import Path
import sys
import threading
import time
from unittest.mock import patch

import cv2
import numpy as np

import valve_perception

if __name__ == "__main__":
    valve_perception.__path__.insert(0, str(Path(sys.argv[1]).resolve() / "valve_perception"))

from test_async_vision import SETTINGS, PERIOD, fixture, pair
from replay_vision import messages, offline, replay, variants
from valve_perception import detector
from valve_perception.valve_detector_node import ValveDetectorNode as Node
from valve_perception.async_vision import AsyncVision, run_callback


def summary(values):
    if len(values) == 0:
        return "n/a"
    xs = np.sort(values)
    return [round(float(x), 3) for x in
            (xs.mean(), *(xs[math.ceil(p * len(xs)) - 1] for p in (.50, .95, .99)))]


def jitter(node, modules):
    """Recheck synchronous normal latency with all paths and rotating order."""
    times = []
    for trial in range(3):
        durations, _, _ = replay(node, modules, fixture(), 100, trial, False)
        times.append(durations)
    for index, name in enumerate(("baseline", "native", "fallback")):
        samples = np.array(times)[:, :, index, :]
        wall, cpu = samples[:, :, 0], samples[:, :, 1]
        print("normal", name, "n=300 all", summary(wall.flatten()),
              "steady", summary(wall[:, 1:].flatten()), "CPU", summary(cpu.flatten()),
              "trial_P95", [summary(row)[2] for row in wall],
              "late", int((wall > 1000 / 15).sum()))


def verify(inputs, accepted):
    # Replay only committed source frames and use their original tracking times.
    reference = offline(Node, detector)
    info, depth, rgb = inputs
    for frame, payload, detection, pixels in accepted:
        pair(inputs, frame.seq, frame.received_ns)
        with patch("time.monotonic", new=lambda: frame.received_ns / 1e9):
            Node._camera_info_callback(reference, info)
            Node._depth_callback(reference, depth)
            Node._image_callback(reference, rgb)
        assert reference.json_pub.msg == payload
        assert reference.detection_pub.msg == detection
        assert hashlib.sha256(reference.annotated_pub.msg.data).digest() == pixels
    assert reference._frame_budget.accepted == len(accepted)


def stream(name, image, count, blocked=False):
    info, depth, rgb = messages(image)
    gate = threading.Event()
    cost, ages, queue_ms, depth_ms, submit_ms, slips = [], [], [], [], [], []
    timings = {"state": [], "xyz": [], "Trigger": []}
    accepted = []
    last_seq, peak, valid = -1, 0, 0

    def detect(job, tracker):
        begin = time.monotonic_ns()
        queue_ms.append((begin - job.frame.received_ns) / 1e6)
        if blocked and not gate.wait(5):
            raise TimeoutError("gate")
        result = run_callback(job, tracker)
        cost.append((time.monotonic_ns() - begin) / 1e6)
        return result

    host = AsyncVision(**SETTINGS, enabled=True, callback=detect)
    start_cpu = time.process_time_ns()
    start = time.monotonic_ns()
    seq = 0
    try:
        while True:
            now = time.monotonic_ns()
            if now - start > 30_000_000_000:
                raise TimeoutError(name)
            if blocked and now - start >= 1_200_000_000:
                gate.set()
            due = start + seq * PERIOD
            if seq < count and now >= due:
                slips.append((now - due) / 1e6)
                frame, evidence = pair((info, depth, rgb), seq, due)
                t = time.perf_counter_ns()
                assert host.receive_depth(depth, info, evidence)
                depth_ms.append((time.perf_counter_ns() - t) / 1e6)
                t = time.perf_counter_ns()
                assert host.submit(rgb, frame)
                submit_ms.append((time.perf_counter_ns() - t) / 1e6)
                seq += 1
            result = host.poll()
            if result:
                assert result.frame.seq > last_seq
                last_seq = result.frame.seq
                age = time.monotonic_ns() - result.frame.received_ns
                assert 0 <= age <= 500_000_000
                ages.append(age / 1e6)
                accepted.append((result.frame, result.json_msg, result.detection_msg,
                                 hashlib.sha256(result.annotated_msg.data).digest()))
                if name.startswith("motor"):
                    assert result.json_msg.data == "[]"
            for label, func in (("state", host.valves), ("xyz", lambda: host.stable_xyz("q")),
                                ("Trigger", host.trigger)):
                t = time.perf_counter_ns()
                reply = func()
                timings[label].append((time.perf_counter_ns() - t) / 1e6)
            valid += reply.success
            stats = host.stats()
            assert stats["active"] <= 1 and stats["pending"] <= 1 and stats["depths"] <= 12
            peak = max(peak, stats["active"] + stats["pending"])
            if seq == count and not stats["active"]:
                break
            time.sleep(0.004)
        seconds = (time.monotonic_ns() - start) / 1e9
        cpu = (time.process_time_ns() - start_cpu) / 1e9
        assert stats.get("failed", 0) == 0
        assert len(cost) == stats["started"]
        assert count == sum(stats.get(k, 0) for k in ("completed", "overwritten", "expired"))
        if blocked:
            assert stats["overwritten"] and stats["expired"]
        if name.startswith("motor"):
            assert valid == 0
        print(name, stats, "peak", peak, "seconds", round(seconds, 3),
              "detector_calls/s", round(len(cost) / seconds, 2),
              "CPU_one_core_pct", round(100 * cpu / seconds, 2))
        print(name, "detect_ms", summary(cost), "queue_ms", summary(queue_ms),
              "accepted_age_ms", summary(ages))
        print(name, "depth_ms", summary(depth_ms), "submit_ms", summary(submit_ms),
              "arrival_slip_ms", summary(slips))
        print(name, "queries", len(timings["Trigger"]), "success", valid,
              {k: summary(v) for k, v in timings.items()})
    finally:
        gate.set()
        host.close()
    verify((info, depth, rgb), accepted)
    print(name, 'exact reference outputs', len(accepted))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("requires assertions")
    cv2.setNumThreads(1)
    node, modules = variants(Path(sys.argv[1]).resolve())
    print("ms: mean P50 P95 P99")
    jitter(node, modules)
    a, b = fixture(), fixture("offset")
    stream("normal", a, 90)
    stream("offset", b, 90)
    stream("motor_A", a[250:], 90)
    stream("motor_B", b[220:], 90)
    stream("blocked", a, 45, True)
