"""In-memory host tests for the color conversion slot."""
from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import weakref

from test_camera_http import IMAGE, camera_media, cv2, exchange, ingest, make_node, np

FULL = "/frame/color.jpg"
LIVE = FULL + "?live=1"


class SharedColor(unittest.TestCase):
    def test_concurrent_gets_photo_and_both_orderings(self):
        with tempfile.TemporaryDirectory() as directory:
            node = make_node(True, directory)
            old = make_node(False)
            for i, paths in enumerate(([LIVE, FULL], [FULL, LIVE]), 1):
                image = IMAGE.copy() if i == 1 else 255 - IMAGE
                for n in (old, node):
                    ingest(n, image=image)
                reference = {p: exchange(old, p) for p in paths}
                stamp = node.media._latest["color"][1]
                self.assertEqual(exchange(node, paths[0]), reference[paths[0]])
                with ThreadPoolExecutor(max_workers=6) as pool:
                    replies = list(pool.map(lambda p: exchange(node, p), paths * 6))
                self.assertEqual(replies, [reference[p] for p in paths] * 6)
                record = json.loads(exchange(node, "/api/photos/capture", {"source": "color"})[1])
                self.assertTrue(record["ok"])
                self.assertEqual(node.photos.read(record["photo"]["name"]), reference[FULL][1])
                self.assertEqual(node.media.get("color")[1], stamp)
                self.assertEqual(node.bridge.calls, i)
                self.assertEqual(node.media.encodes["live"], i)
                self.assertEqual(node.media.encodes["color"], i)

    def test_inflight_old_conversion_cannot_replace_next_input(self):
        node = make_node(True)
        media = node.media
        entered, release = threading.Event(), threading.Event()
        real = node.bridge.imgmsg_to_cv2

        def convert(msg, desired_encoding):
            if msg is IMAGE:
                entered.set()
                if not release.wait(2):
                    raise RuntimeError("input blocked behind conversion")
            return real(msg, desired_encoding)

        node.bridge.imgmsg_to_cv2 = convert
        newer = 255 - IMAGE
        first = time.monotonic()
        media.put("color", IMAGE, first)
        with ThreadPoolExecutor(max_workers=4) as pool:
            old = pool.submit(media.get, "color", True)
            try:
                self.assertTrue(entered.wait(1))
                second = time.monotonic()
                pool.submit(media.put, "color", newer, second).result(timeout=.5)
                full = pool.submit(media.get, "color")
                low = pool.submit(media.get, "color", True)
            finally:
                release.set()
            self.assertEqual(old.result()[1], first)
            self.assertEqual(full.result()[1], second)
            self.assertEqual(low.result()[1], second)
        reference = make_node(False)
        ingest(reference, image=newer)
        for path in (FULL, LIVE):
            self.assertEqual(exchange(node, path), exchange(reference, path))
        self.assertEqual(node.bridge.calls, 2)

    def test_slow_full_jpeg_does_not_block_live(self):
        node = make_node(True)
        ingest(node)
        entered, release = threading.Event(), threading.Event()
        encode = cv2.imencode

        def slow_full(ext, image, options):
            if options[-1] == 85:
                entered.set()
                if not release.wait(2):
                    raise RuntimeError("blocked")
            return encode(ext, image, options)

        with patch.object(cv2, "imencode", side_effect=slow_full), ThreadPoolExecutor(2) as pool:
            full = pool.submit(exchange, node, FULL)
            try:
                self.assertTrue(entered.wait(1))
                live = pool.submit(exchange, node, LIVE)
                self.assertEqual(live.result(timeout=.75)[0], 200)
                self.assertEqual(node.bridge.calls, 1)
            finally:
                release.set()
            self.assertEqual(full.result()[0], 200)

    def test_no_pin_on_oversize_or_aliased_buffers(self):
        node = make_node(True)
        for image in (np.zeros((481, 640, 3), np.uint8),
                      np.zeros((960, 640, 3), np.uint8)[:360]):
            ingest(node)
            with patch.object(node.bridge, "imgmsg_to_cv2", return_value=image) as convert:
                for path in (FULL, LIVE):
                    self.assertEqual(exchange(node, path)[0], 200)
                self.assertEqual(convert.call_count, 2)
                self.assertIsNone(node.media._latest["color"][2])

    def test_bounded_slot_disconnect_bad_frame_and_recovery(self):
        node = make_node(True)
        refs = []

        def convert(msg, desired_encoding):
            if msg is None:
                raise ValueError("corrupt")
            out = np.zeros((480, 640, 3), np.uint8)
            refs.append(weakref.ref(out))
            return out

        node.bridge.imgmsg_to_cv2 = convert
        for _ in range(24):
            ingest(node)
            self.assertTrue(all(ref() is None for ref in refs))
            self.assertEqual(exchange(node, LIVE)[0], 200)
            self.assertEqual(exchange(node, FULL)[0], 200)
            self.assertEqual(len(node.media._cached), 2)
            self.assertEqual(refs[-1]().nbytes, camera_media.MAX_SHARED_BYTES)
            self.assertIsNone(node.media._latest["color"][0])
        self.assertEqual(len(refs), 24)
        future = time.monotonic() + 3
        with patch.object(camera_media, "time") as clock:
            clock.monotonic.return_value = future
            for path in (FULL, LIVE):
                self.assertEqual(exchange(node, path)[0], 503)
        ingest(node, image=None)
        for path in (FULL, LIVE):
            self.assertEqual(exchange(node, path)[0], 503)
        self.assertIsNone(refs[-1]())
        ingest(node)
        self.assertEqual(exchange(node, FULL)[0], 200)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    unittest.main()
