"""Offline Jetson three-way deadline check. Use the same invocation as replay_vision.

Run from the project root with the native build-lib path as argv[1]. The paired
pass rotates execution order on identical frames with source time controlled.
The live-clock pass measures acceptance from actual source time, not completion.
An accepted motor frame must have an empty detection list and no stable XYZ.
"""
from pathlib import Path
import sys
from unittest.mock import patch

import cv2
import numpy as np
import valve_perception

if __name__ == "__main__":
    valve_perception.__path__.insert(0, str(Path(sys.argv[1]).resolve() / "valve_perception"))

from replay_vision import replay, variants
from replay_async_vision import stream, summary
from test_async_vision import fixture
from valve_perception import async_vision, detector


def main():
    if not __debug__:
        raise RuntimeError("requires assertions")
    cv2.setNumThreads(1)
    node, (installed, current, _) = variants(Path(sys.argv[1]).resolve())
    assert detector._excludes is not None
    modules = (installed, current, detector)
    labels = ("installed", "phase6", "phase7")
    a, b = fixture(), fixture("offset")
    print("ms: mean P50 P95 P99. Deadline 500 ms. Stream cadence 15 Hz.")
    for name, image, pairs in (("normal", a, 100), ("offset", b, 30),
                               ("motor_A", a[250:], 6), ("motor_B", b[220:], 6)):
        motor = name.startswith("motor")
        data = []
        print("paired", name)
        for trial in range(3):
            values, coords, ok = replay(node, modules, image, pairs, trial, motor)
            print("trial", trial+1, "exact", len(values), "detections", len(coords),
                  "stable", ok, "xyz_span", np.ptp(coords, axis=0) if coords else None)
            data.extend(values)
        for label, samples in zip(labels, np.asarray(data).transpose(1, 0, 2)):
            wall, cpu = samples.T
            print(name, label, "n", len(wall), "wall", summary(wall), "cpu", summary(cpu),
                  "within_500", int((wall <= 500).sum()), "within_15Hz", int((wall <= 1000/15).sum()))
        for label, module in zip(labels, modules):
            print("wall-clock", name, label)
            with patch.object(async_vision, "ValveTracker", module.ValveTracker):
                stream(name, image, 90)


if __name__ == "__main__":
    main()
