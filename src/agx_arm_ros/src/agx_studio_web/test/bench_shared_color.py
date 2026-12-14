"""Offline HTTP comparison. Use from project root with ROS Humble Python libraries.

Run before and after changing CameraMedia. The standard bench_camera_http.py
uses a counting identity bridge. This companion also converts synthetic RGB8
using the installed CvBridge. No node, hardware or external network is used.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import math
import resource
import subprocess
import statistics
import time
from types import SimpleNamespace

from test_camera_http import ROOT, camera_media, cv2, exchange, ingest, make_node, np

FULL = "/frame/color.jpg"
LIVE = FULL + "?live=1"


class RGBBridge:
    def __init__(self):
        from cv_bridge import CvBridge
        self.bridge = CvBridge()
        self.calls = 0

    def imgmsg_to_cv2(self, msg, desired_encoding):
        self.calls += 1
        return self.bridge.imgmsg_to_cv2(msg, desired_encoding)


def retained(media):
    # Reachable payload bytes, excluding Python headers, test inputs and HTTP buffers.
    slot = media._latest["color"]
    raw = slot[0] if slot[0] is not None else slot[2]
    size = raw.nbytes if isinstance(raw, np.ndarray) else len(raw.data)
    return size + sum(len(jpeg) for jpeg, _ in media._cached.values())


def measure(frames, paths, mode, bridge, pool):
    node = make_node(True)
    if bridge == "rgb8":
        node.media.bridge = node.bridge = RGBBridge()
    times = []
    cpu = time.process_time_ns()
    start = time.perf_counter_ns()
    for frame in frames:
        t = time.perf_counter_ns()
        ingest(node, "color", frame)
        if mode == "parallel":
            futures = [pool.submit(exchange, node, path) for path in paths]
            results = [future.result() for future in futures]
        else:
            results = [exchange(node, path) for path in paths]
        for code, data in results:
            if code != 200 or not data.startswith(b"\xff\xd8"):
                raise RuntimeError("invalid JPEG")
        times.append((time.perf_counter_ns() - t) / 1e6)
    wall = time.perf_counter_ns() - start
    cpu = time.process_time_ns() - cpu
    return (cpu / 1e6, wall / 1e6, statistics.median(times),
            sorted(times)[math.ceil(.95 * len(times)) - 1],
            node.bridge.calls, retained(node.media))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bridge", choices=("fixture", "rgb8"))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--paired", metavar="TRUSTED_COMMIT",
                        help="alternate with CameraMedia from a reviewed local Git revision")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    rng = np.random.default_rng(112)
    frames = [rng.integers(0, 256, (360, 640, 3), dtype=np.uint8) for _ in range(24)]
    if args.bridge == "rgb8":
        frames = [SimpleNamespace(encoding="rgb8", height=360, width=640, step=640 * 3,
                                  is_bigendian=False, data=frame.tobytes()) for frame in frames]
    versions = {"current": camera_media.CameraMedia}
    if args.paired:
        # Only execute the explicitly selected, trusted local adapter in memory.
        path = "src/agx_arm_ros/src/agx_studio_web/agx_studio_web/camera_media.py"
        ref = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                       args.paired + "^{commit}"], cwd=ROOT, text=True).strip()
        source = subprocess.check_output(["git", "show", ref + ":" + path], cwd=ROOT)
        namespace = {}
        exec(compile(source, ref + ":" + path, "exec"), namespace)
        versions["baseline"] = namespace["CameraMedia"]
        print("baseline", ref)
    print("bridge", args.bridge, "OpenCV", cv2.__version__, "runs", args.runs)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for mode, paths in (("idle", []), ("live", [LIVE]), ("four-live", [LIVE] * 4),
                            ("full+live", [FULL, LIVE]), ("parallel", [FULL, LIVE])):
            points = {tag: [] for tag in versions}
            for i in range(-1, args.runs):
                for tag in (versions if i % 2 else reversed(versions)):
                    camera_media.CameraMedia = versions[tag]
                    row = measure(frames if i >= 0 else frames[:2], paths, mode, args.bridge, pool)
                    if i >= 0:
                        points[tag].append(row)
            camera_media.CameraMedia = versions["current"]
            for tag, rows in points.items():
                cpu, wall, p50, p95, calls, size = map(statistics.median, zip(*rows))
                print(f"{mode} {tag} cpu_ms={cpu:.3f} wall_ms={wall:.3f} input_p50_ms={p50:.3f} "
                      f"input_p95_ms={p95:.3f} calls={calls} retained_bytes={size}")
                if args.paired:
                    print("raw", mode, tag, rows)
    print("process_peak_rss_KiB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main()
