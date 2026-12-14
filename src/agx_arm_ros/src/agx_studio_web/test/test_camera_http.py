"""Exercise the actual host handlers with injected messages, never a ROS node or device.

Run from the root. WEB_TEST_TREE=index reads the staged host directly from Git;
the working tree also includes the optional panel stream and image worker.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.server import BaseHTTPRequestHandler
from io import BytesIO
import json
import logging
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlparse

import cv2
import numpy as np

PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parents[3]
sys.path[:0] = [str(PKG), str(PKG.parent / "agx_studio_common")]
from agx_studio_common.frame_budget import FrameBudget
from agx_studio_web import camera_http, camera_media
from agx_studio_web.photo_store import PhotoStore

HOST = PKG / "agx_studio_web/web_camera_valve.py"
TREE = os.environ.get("WEB_TEST_TREE", "work")
if TREE == "work":
    SOURCE = HOST.read_text()
else:
    ref = "" if TREE == "index" else TREE
    SOURCE = subprocess.check_output(["git", "show", ref + ":" + str(HOST.relative_to(ROOT))],
                                     cwd=ROOT, text=True)
TREE_AST = ast.parse(SOURCE)
PANEL = "'/frame/panel.jpg'" in SOURCE
STREAMS = ("color", "valve", "panel") if PANEL else ("color", "valve")
IMAGE = np.random.default_rng(112).integers(0, 256, (360, 640, 3), dtype=np.uint8)


def load_host():
    """Compile original class, selecting only image initialization from __init__."""
    parts = [n for n in TREE_AST.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))
             and n.name in ("json_safe", "ValveWebNode")]
    cls = next(n for n in parts if n.name == "ValveWebNode")
    init = next(n for n in cls.body if getattr(n, "name", "") == "__init__")
    assert init.args.kwonlyargs[0].arg == "demand_media"
    assert ast.literal_eval(init.args.kw_defaults[0]) is False
    setup = []
    for stmt in init.body:
        if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "self.media":
            setup.append(stmt)
        if isinstance(stmt, ast.If) and ast.unparse(stmt.test) == "demand_media":
            setup.append(stmt)
    assert len(setup) == 2
    env = dict(globals(), Node=object, CvBridgeError=ValueError,
               _exception_logger=logging.getLogger("test.camera"), rclpy=NS(ok=lambda: True))
    exec(compile(ast.Module(parts, []), str(HOST), "exec"), env)
    return env["ValveWebNode"], compile(ast.Module(setup, []), str(HOST), "exec")


Host, SETUP = load_host()


class Bridge:
    def __init__(self):
        self.calls = 0

    def imgmsg_to_cv2(self, msg, desired_encoding):
        assert desired_encoding == "bgr8"
        self.calls += 1
        if msg is None:
            raise ValueError("invalid fixture")
        return msg


def make_node(demand, directory=None):
    node = Host.__new__(Host)
    node.bridge = Bridge()
    exec(SETUP, {"self": node, "demand_media": demand})
    node._lock = threading.Lock()
    node._preview_budget = FrameBudget(10)
    node._frames = dict.fromkeys(STREAMS)
    node._live_color = None
    node._photo_frames_at = dict.fromkeys(STREAMS, 0.)
    node._image_condition = threading.Condition()
    node._images_closed = node._closing = False
    node._pending_images = {}
    node._result = "fixture detection"
    node.get_parameter = lambda key: NS(value="/" + key)
    if directory:
        node.photos = PhotoStore(directory)
    node.security = NS(authenticate=lambda headers, method: (
        "viewer" if headers.get("Origin") == "https://studio.example" else None),
        audit=Mock(), session_headers=lambda _: [])
    node.handler = node._handler()
    return node


def ingest(node, name="color", image=IMAGE):
    # Advance this stream by one admission interval without sleeping during tests.
    node._preview_budget.last.pop(name, None)
    node._image(image, name)
    if hasattr(node, "_encode_images"):
        msg, at = node._pending_images.pop(name)
        node._encode_image(msg, name, at)


def request(path, data=None, origin="https://studio.example"):
    body = b"" if data is None else json.dumps(data).encode()
    method = "GET" if data is None else "POST"
    return (f"{method} {path} HTTP/1.1\r\nHost: studio.example\r\nOrigin: {origin}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n").encode() + body


def exchange(node, path, data=None, **kwargs):
    # Run the actual HTTP parser, authorization, do_GET/do_POST and audit.
    h = node.handler.__new__(node.handler)
    h.rfile = BytesIO(request(path, data, **kwargs))
    h.wfile = BytesIO()
    h.client_address = ("local", 0)
    h.connection = NS(gettimeout=lambda: None, settimeout=lambda _: None)
    h.handle_one_request()
    head, body = h.wfile.getvalue().split(b"\r\n\r\n", 1)
    return int(head.split()[1]), body


class CameraTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.node = make_node(True, self.tmp.name)

    def test_managed_entry_opt_in(self):
        # Evaluate only the constructor call, never the ROS startup or worker.
        main = next(n for n in TREE_AST.body if getattr(n, "name", "") == "main")
        calls = [n for n in ast.walk(main) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == "ValveWebNode"]
        self.assertEqual(len(calls), 1)
        code = compile(ast.Expression(calls[0]), str(HOST), "eval")
        for value in (None, "", "0", "true", " 1", "1"):
            with self.subTest(value=value):
                env = {} if value is None else {"AGX_WEB_DEMAND_MEDIA": value}
                build = Mock(side_effect=lambda *, demand_media: make_node(demand_media))
                node = eval(code, {"ValveWebNode": build, "os": NS(environ=env)})
                build.assert_called_once_with(demand_media=value == "1")
                self.assertEqual(isinstance(node.media, camera_media.CameraMedia), value == "1")

    def test_default_comparison_and_dimensions(self):
        old = make_node(False)
        self.assertIsNone(old.media)
        for name in STREAMS:
            ingest(old, name)
            ingest(self.node, name)
            for query in ("", "?live=1"):
                path = "/frame/" + name + ".jpg" + query
                code, jpeg = exchange(self.node, path)
                self.assertEqual(code, 200)
                self.assertEqual((code, jpeg), exchange(old, path))
                img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                live = name == "color" and query
                self.assertEqual(img.shape[:2], (270, 480) if live else (360, 640))
                expected = cv2.resize(IMAGE, (480, 270)) if live else IMAGE
                quality = 60 if live else 85
                self.assertEqual(jpeg, cv2.imencode(".jpg", expected,
                                 [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes())

    def test_no_viewers_budget_and_concurrent_sharing(self):
        n = self.node
        for _ in range(20):
            for name in STREAMS:
                ingest(n, name)
        n._image(IMAGE, STREAMS[-1])
        self.assertEqual(n._preview_budget.dropped, 1)
        self.assertEqual(sum(n.media.encodes.values()), 0)
        self.assertEqual(n.bridge.calls, 0)
        self.assertEqual(n._pending_images, {})
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: exchange(n, "/frame/color.jpg?live=1"), range(24)))
        self.assertEqual(len(set(responses)), 1)
        self.assertEqual(responses[0][0], 200)
        self.assertEqual(n.media.encodes["live"], 1)
        self.assertEqual(n.bridge.calls, 1)

    def test_bad_missing_stale_and_recovered(self):
        n = self.node
        for name in STREAMS:
            url = f"/frame/{name}.jpg"
            self.assertEqual(exchange(n, url)[0], 503)
            n.media.put(name, IMAGE, time.monotonic() - 3)
            self.assertEqual(exchange(n, url)[0], 503)
            ingest(n, name)
            self.assertEqual(exchange(n, url)[0], 200)
            ingest(n, name, None)
            self.assertEqual(exchange(n, url)[0], 503)
            ingest(n, name)
            self.assertEqual(exchange(n, url)[0], 200)

    def test_authorization_photo_metadata_and_expiration(self):
        n = self.node
        url = "/api/photos/capture"
        for path in ("/frame/color.jpg", "/stream/color.mjpg"):
            self.assertEqual(exchange(n, path, origin="https://other.example")[0], 401)
        self.assertEqual(exchange(n, url, {"source": "color"}, origin="null")[0], 401)
        self.assertEqual(n.bridge.calls, 0)
        self.assertEqual(n.photos.list(), [])
        n.media.put("color", IMAGE, time.monotonic() - 3)
        for source in ("panel", "color", "invalid"):
            self.assertFalse(json.loads(exchange(n, url, {"source": source})[1])["ok"])
        self.assertEqual(n.photos.list(), [])
        for name in ("color", "valve"):
            ingest(n, name)
            jpeg = exchange(n, f"/frame/{name}.jpg")[1]
            result = json.loads(exchange(n, url, {"source": name})[1])
            self.assertTrue(result["ok"])
            record = result["photo"]
            self.assertEqual(n.photos.read(record["name"]), jpeg)
            self.assertEqual(record["sha256"], hashlib.sha256(jpeg).hexdigest())
            meta = record["metadata"]
            self.assertEqual(meta["latest_detector_result"], n._result)
            self.assertEqual(meta["topic"], "/color_topic" if name == "color" else "/annotated_topic")
            self.assertTrue(0 <= meta["frame_age_s"] <= 2)
            self.assertEqual(n.security.audit.record.call_args.args[1:],
                             ("viewer", url, {"source": name}, {"ok": True}))
        # A frame may expire between HTTP retrieval and PhotoStore.capture.
        with patch.object(n.media, "get", return_value=(jpeg, time.monotonic() - 3)):
            self.assertFalse(json.loads(exchange(n, url, {"source": "valve"})[1])["ok"])
        self.assertEqual(len(n.photos.list()), 2)

    def test_worker_shutdown_if_present(self):
        n = self.node
        if not hasattr(n, "_encode_images"):
            self.assertFalse(PANEL)
            return
        n.chassis_direction = n.chassis = n.server = Mock()
        n._ws_loop = None
        started = threading.Event()
        put = n.media.put
        def report(*args):
            put(*args)
            started.set()
        n.media.put = report
        n._image_worker = threading.Thread(target=n._encode_images)
        n._image_worker.start()
        try:
            n._image(IMAGE, "color")
            self.assertTrue(started.wait(2))
            self.assertEqual(n.bridge.calls, 0)
        finally:
            n.close()
        self.assertFalse(n._image_worker.is_alive())
        self.assertEqual(n._pending_images, {})

    def stream(self, name, *, slow=False):
        client, server = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(server.close)
        client.settimeout(2)
        if slow:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        pool = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(pool.shutdown)
        def run():
            with server:
                self.node.handler(server, ("local", 0), None)
        future = pool.submit(run)
        client.sendall(request(f"/stream/{name}.mjpg"))
        return client, future

    def test_multipart_no_repeat_and_disconnect(self):
        for name in STREAMS:
            ingest(self.node, name)
            client, worker = self.stream(name)
            with client.makefile("rb") as f:
                self.assertIn(b"200", f.readline())
                while f.readline().strip():
                    pass
                def frame():
                    self.assertEqual(f.readline(), b"--frame\r\n")
                    self.assertIn(b"image/jpeg", f.readline())
                    size = int(f.readline().split(b":")[1])
                    self.assertEqual(f.readline(), b"\r\n")
                    data = f.read(size)
                    self.assertEqual(f.read(2), b"\r\n")
                    return data
                first = frame()
                time.sleep(0.17)
                ingest(self.node, name, 255 - IMAGE)
                self.assertNotEqual(frame(), first)
            client.close()
            worker.result(timeout=1)

    def test_stall_disconnect_and_write_deadline(self):
        n = self.node
        ingest(n)
        with patch.object(camera_http, "WRITE_TIMEOUT", 0.1):
            client, worker = self.stream("color", slow=True)
            worker.result(timeout=1)
            client.close()
        client, worker = self.stream("color")
        self.assertIn(b"200", client.recv(2048))
        with patch.object(camera_media, "time", NS(monotonic=lambda: time.monotonic() + 3)):
            while client.recv(65536):
                pass
            worker.result(timeout=1)
        client.close()


if __name__ == "__main__":
    cv2.setNumThreads(1)
    print("host:", TREE, "sha256:", hashlib.sha256(SOURCE.encode()).hexdigest(),
          "streams:", STREAMS, "queued:", hasattr(Host, "_encode_images"), flush=True)
    unittest.main()
