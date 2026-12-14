"""Deterministic cadence experiment. No image, ROS, network or wall-clock access.

All paths consume the same ordered (arrival seconds, nonzero source ID) trace.
Output times are selection times, NOT decoder measurements. The old path models
a 10 Hz FrameBudget, instantaneous encoding and a fixed 68 ms cache poll. Only
the legacy accounting column counts polls; no path emits an old frame twice.
The native model assumes no pending conversion, stale callbacks or codec errors.
"""
from bisect import bisect_right
from math import ceil

PERIOD = 1 / 15


def synthetic(seconds=60, *, loss=0, late=0):
    """Optional periodic missing callbacks and 20 ms delivery jitter."""
    return [(i * PERIOD + (.020 if late and i % late == 0 else 0), i + 1)
            for i in range(15 * seconds) if not loss or (i + 1) % loss]


def legacy(trace, seconds):
    cache = []
    for t, serial in trace:
        if not cache or t - cache[-1][0] >= .1 - 1e-9:
            cache.append((t, serial))
    times = [t for t, _ in cache]
    polls = 0
    fresh = []
    for i in range(ceil(seconds / .068)):
        t = i * .068
        j = bisect_right(times, t) - 1
        if j < 0:
            continue
        polls += 1
        serial = cache[j][1]
        if not fresh or fresh[-1][1] != serial:
            fresh.append((t, serial))
    return fresh, polls


def native(trace, tolerance=.003):
    # Mirror ros_frames.LatestFrame.read.receive, assuming pending is clear.
    # None removes only the time gate to estimate its maximum contribution.
    due = 0.
    last = None
    fresh = []
    for t, serial in trace:
        if serial == last:
            continue
        last = serial
        if tolerance is not None and t < due - tolerance:
            continue
        due = max(t - .015, due) + PERIOD
        fresh.append((t, serial))
    return fresh


def stats(rows, seconds):
    gaps = sorted((b[0] - a[0]) * 1000 for a, b in zip(rows, rows[1:]))
    return (len(rows), round(len(rows) / seconds, 3),
            *(round(gaps[ceil(p * len(gaps)) - 1], 2) if gaps else None
              for p in (.50, .95, .99)))


if __name__ == "__main__":
    print("SYNTHETIC 60 s: count, unique Hz, P50/P95/P99 selection gap ms")
    for loss, late in ((0, 0), (0, 65), (14, 0), (14, 65)):
        trace = synthetic(loss=loss, late=late)
        old, polls = legacy(trace, 60)
        print("loss_every", loss, "late_every", late, "polls", polls,
              "repeat_reads", polls - len(old))
        for name, rows in (("legacy_unique", old), ("gate_3ms", native(trace)),
                           ("gate_8ms", native(trace, .008)),
                           ("ungated", native(trace, None))):
            print(name, stats(rows, 60))
