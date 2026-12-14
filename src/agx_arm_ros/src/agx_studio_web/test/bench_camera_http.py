"""Offline A/B: identical admitted input, HTTP parser, payload and OpenCV options."""
import statistics
import time

from test_camera_http import cv2, exchange, ingest, make_node, np


def measure(frames, paths, demand):
    node = make_node(demand)
    begin_cpu = time.process_time_ns()
    start = time.perf_counter_ns()
    for frame in frames:
        ingest(node, "color", frame)
        for path in paths:
            status, data = exchange(node, path)
            if status != 200 or not data.startswith(b"\xff\xd8"):
                raise RuntimeError("invalid JPEG")
    wall = time.perf_counter_ns() - start
    cpu = time.process_time_ns() - begin_cpu
    return cpu / 1e6, wall / 1e6, node.bridge.calls


if __name__ == "__main__":
    cv2.setNumThreads(1)
    rng = np.random.default_rng(112)
    frames = [rng.integers(0, 256, (360, 640, 3), dtype=np.uint8) for _ in range(24)]
    full = "/frame/color.jpg"
    live = full + "?live=1"
    print("640x360 color, 24 admitted frames, 3 paired runs, 1 OpenCV thread", cv2.__version__)
    for name, paths in [("idle", []), ("live", [live]), ("four-live", [live] * 4),
                        ("full+live", [full, live])]:
        points = {False: [], True: []}
        for mode in points:
            measure(frames[:2], paths, mode)
        for run in range(3):
            for mode in ([False, True] if run % 2 == 0 else [True, False]):
                points[mode].append(measure(frames, paths, mode))
        for mode, rows in points.items():
            cpu, wall, conversions = map(statistics.median, zip(*rows))
            print(f"{name} demand={mode} median_cpu_ms={cpu:.3f} median_wall_ms={wall:.3f}"
                  f" bridge_calls={conversions} cpu_ms_per_input={cpu/len(frames):.3f}")
