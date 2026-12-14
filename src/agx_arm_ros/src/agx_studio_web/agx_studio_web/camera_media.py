"""Demand-only JPEG adapter for the existing Web image callbacks and handlers."""
import threading
import time

import cv2


# Keep at most one independently owned preview input, up to 640 x 480 BGR.
MAX_SHARED_BYTES = 640 * 480 * 3


class CameraMedia:
    """One admitted ROS message per stream. HTTP workers share encoded variants."""

    def __init__(self, bridge):
        self.bridge = bridge
        self._state = threading.Lock()
        self._latest = {}
        self._cached = {}
        self._locks = {name: threading.Lock() for name in ('color', 'valve', 'panel')}
        self._locks['live'] = threading.Lock()
        self._conversion = threading.Lock()
        self.encodes = {name: 0 for name in self._locks}

    def put(self, name, msg, received_at):
        # Call after the existing per-stream admission check. Never block on JPEG.
        with self._state:
            old = self._latest.get(name)
            if old is None or received_at > old[1]:
                self._latest[name] = (msg, received_at, None)

    def _input(self, name, variant):
        with self._state:
            current = self._latest.get(name)
        if current is None:
            return None, (None, 0.)
        msg, at, bgr = current
        if not 0 <= time.monotonic() - at <= 2:
            return None, (None, at)
        cached = self._cached.get(variant)
        if cached and cached[1] == at:
            return None, cached
        if bgr is None:
            bgr = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
            # Don't pin an oversized backing array or overwrite a later put().
            if (name == 'color' and bgr.flags.owndata and bgr.flags.c_contiguous
                    and bgr.nbytes <= MAX_SHARED_BYTES):
                with self._state:
                    if self._latest[name] is current:
                        self._latest[name] = (None, at, bgr)
        return bgr, (None, at)

    def get(self, name, live=False):
        variant = 'live' if name == 'color' and live else name
        with self._locks[variant]:
            if name == 'color':
                # Only the conversion is shared. Independent encoders may run
                # concurrently on the immutable image after releasing this lock.
                with self._conversion:
                    image, result = self._input(name, variant)
            else:
                image, result = self._input(name, variant)
            if image is None:
                return result
            at = result[1]
            quality = 85
            if variant == 'live':
                h, w = image.shape[:2]
                if w > 480:
                    image = cv2.resize(image, (480, max(1, round(h * 480 / w))))
                quality = 60
            ok, data = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, quality])
            if not ok or time.monotonic() - at > 2:
                return None, at
            self.encodes[variant] += 1
            self._cached[variant] = (data.tobytes(), at)
            return self._cached[variant]
