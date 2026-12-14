"""Offline tests for JPEG demand, shared frames and stale RTC input."""
import asyncio
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np

from agx_studio_web.camera_media import CameraMedia
from ros_frames import LatestFrame, convert, decoder


class JPEG(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock()
        self.bridge.imgmsg_to_cv2.return_value = np.full((480, 640, 3), (0, 0, 200), np.uint8)
        self.media = CameraMedia(self.bridge)

    def test_idle_then_concurrent_readers(self):
        now = time.monotonic()
        for i in range(80):
            self.media.put('color', i, now - (79-i)/100)
        self.bridge.imgmsg_to_cv2.assert_not_called()
        with ThreadPoolExecutor(max_workers=5) as pool:
            replies = list(pool.map(lambda _: self.media.get('color'), range(20)))
        self.assertTrue(all(r is replies[0] for r in replies))
        self.assertEqual(replies[0][1], now)
        self.bridge.imgmsg_to_cv2.assert_called_once_with(79, desired_encoding='bgr8')
        self.assertEqual(sum(self.media.encodes.values()), 1)
        self.media.put('color', 'late', now-.01)
        self.assertIs(self.media.get('color'), replies[0])
        self.assertEqual(self.media.get('valve'), (None, 0.))

    def test_variants_and_expiration(self):
        for name in ('panel', 'valve', 'color'):
            self.media.put(name, 1, time.monotonic())
            jpg, at = self.media.get(name, True)
            pixels = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(pixels.shape[1], 480 if name == 'color' else 640)
            self.assertEqual(self.media.get(name)[1], at)
        self.assertEqual(set(self.media.encodes.values()), {1})
        with unittest.mock.patch('agx_studio_web.camera_media.time.monotonic', return_value=at+3):
            self.assertIsNone(self.media.get('color')[0])
            self.assertIsNone(self.media.get('valve')[0])

    def test_input_not_blocked_by_encoding(self):
        started = threading.Event()
        release = threading.Event()

        def slow(*args, **kwargs):
            started.set()
            release.wait(2)
            return np.zeros((4, 4, 3), np.uint8)

        self.bridge.imgmsg_to_cv2.side_effect = slow
        t = time.monotonic()
        self.media.put('valve', 1, t)
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.submit(self.media.get, 'valve')
            self.assertTrue(started.wait(1))
            try:
                pool.submit(self.media.put, 'valve', 2, time.monotonic()).result(timeout=.5)
            finally:
                release.set()
            self.assertEqual(pending.result()[1], t)
        self.assertGreater(self.media.get('valve')[1], t)


class NativeJPEG(unittest.IsolatedAsyncioTestCase):
    def test_native_jpeg_to_420(self):
        from array import array
        pixels = np.full((480, 640, 3), (0, 0, 200), np.uint8)
        ok, data = cv2.imencode('.jpg', pixels)
        self.assertTrue(ok)
        msg = SimpleNamespace(data=array('B', data.tobytes()))
        image = convert(msg, decoder())
        self.assertEqual(image.shape, (540, 480))
        decoded = cv2.cvtColor(image, cv2.COLOR_YUV2RGB_I420)
        self.assertTrue(np.allclose(decoded[42, 0], [200, 0, 0], atol=4))
        for bad in [b'', b'jpeg', b'\xff\xd8bad', bytes(2*1024*1024+1)]:
            with self.assertRaises(ValueError):
                convert(SimpleNamespace(data=bad), decoder())

    async def test_two_receivers_stale_and_late_publish(self):
        sessions = {'peer': object()}
        hub = LatestFrame(sessions, 15)
        waiting = [asyncio.create_task(hub.next(0)) for _ in range(2)]
        await asyncio.sleep(.01)
        at = time.monotonic()
        hub.publish(0, at - 2, b'expired')
        hub.publish(0, at, b'new')
        self.assertEqual(await asyncio.gather(*waiting), [(b'new', 1, at)]*2)
        hub.reset()
        hub.publish(0, at, b'previous session')
        self.assertIsNone(hub.image)
        sessions.clear()
        hub.publish(1, at, b'idle')
        self.assertEqual(hub.fetches, 1)
        self.assertEqual(hub.skipped, 3)
