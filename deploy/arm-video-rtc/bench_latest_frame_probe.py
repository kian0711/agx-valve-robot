"""Offline only. Compare the active reader and optional patch on identical MJPEG."""
import hashlib
import statistics
import sys
import time
from types import SimpleNamespace

from test_latest_frame_probe import Reader, FrameTiming, instrumented, jpeg, message, ros_frames
from latest_frame_probe import LatestFrameProbe


def measure(module, frames, enabled):
    at = 0.
    clock = SimpleNamespace(monotonic=lambda: at, monotonic_ns=lambda: round(at * 1e9))
    timing = FrameTiming("offline") if enabled else None
    reader = Reader(module, timing, clock=clock)
    times = []

    def frame(msg):
        nonlocal at
        at += .067
        start = time.perf_counter_ns()
        reader.callback(msg)
        reader.deliver()
        times.append(time.perf_counter_ns() - start)

    start = time.process_time_ns()
    reader.run(lambda msg=msg: frame(msg) for msg in frames)
    cpu = (time.process_time_ns() - start) / len(times) / 1000
    assert reader.hub.fetches == len(frames)
    assert not reader.hub.errors and not reader.hub.skipped
    if timing:
        assert len(timing.snapshot()) == len(frames)
        assert not any(row.frame is not None for row in timing.snapshot())
    digest = hashlib.sha256(reader.hub.image).hexdigest()
    return (cpu, statistics.median(times) / 1000,
            sorted(times)[(len(times)*95-1)//100] / 1000), digest


def overhead():
    timing = FrameTiming("offline")
    probe = LatestFrameProbe(timing)
    start = time.process_time_ns()
    for i in range(12000):
        ticket = probe.begin(0, time.monotonic(), (1, i), 1)
        probe.finish(ticket, "accepted")
    per_record = (time.process_time_ns() - start) / 12000 / 1000
    rows = timing.snapshot()
    assert len(rows) == 2048
    estimate = sum(sys.getsizeof(row) + sum(sys.getsizeof(getattr(row, field))
                   for field in row.__slots__) for row in rows)
    start = time.process_time_ns()
    for _ in range(20):
        snapshot = probe.snapshot(1)
    per_read = (time.process_time_ns() - start) / 20 / 1e6
    assert snapshot["counts"]["accepted"] == 2048
    return per_record, per_read, estimate


def main():
    data = jpeg()
    frames = [message(data, 10**18 + i * 67_000_000) for i in range(120)]
    patched = instrumented()
    versions = [(ros_frames, False), (patched, False), (patched, True)]
    results = [[], [], []]
    reference = None
    for module, enabled in versions:
        measure(module, frames[:10], enabled)
    for run in range(6):
        for index in [(run + j) % 3 for j in range(3)]:
            module, enabled = versions[index]
            row, digest = measure(module, frames, enabled)
            reference = reference or digest
            assert digest == reference
            results[index].append(row)
    print("6 x 120 frames. CPU us/input, callback+delivery P50/P95 us")
    for name, rows in zip(("original", "disabled", "enabled"), results):
        print(name, [round(statistics.median(v), 2) for v in zip(*rows)])
        print("raw", name, rows)
    print("probe CPU us/record, full snapshot CPU ms, row bytes incl repeated values",
          [round(statistics.median(v), 2) for v in zip(*(overhead() for _ in range(3)))])


if __name__ == "__main__":
    main()
