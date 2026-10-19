"""Model-free circular valve-wheel detector using progressive Hough thresholds.

This detects circular geometry, not the semantic class of every valve. A high
score means the circumference has strong edge support, not VLM confidence.
"""

from dataclasses import dataclass
from typing import List, Tuple
import math
import time

import cv2
import numpy as np


@dataclass
class ValveDetection:
    x: int
    y: int
    width: int
    height: int
    score: float


def _clip_box(x: int, y: int, w: int, h: int, image_shape) -> Tuple[int, int, int, int]:
    height, width = image_shape[:2]
    x = max(0, min(x, width - 1))
    y = max(0, min(y, height - 1))
    w = max(1, min(w, width - x))
    h = max(1, min(h, height - y))
    return int(x), int(y), int(w), int(h)


def _circumference_support(edge_band: np.ndarray, cx: float, cy: float,
                           radius: float) -> Tuple[float, float]:
    """Return visible circumference fraction and fraction supported by edges."""
    angles = np.linspace(0.0, 2.0 * np.pi, 120, endpoint=False)
    xs = np.rint(cx + radius * np.cos(angles)).astype(int)
    ys = np.rint(cy + radius * np.sin(angles)).astype(int)
    height, width = edge_band.shape
    visible = (xs >= 0) & (xs < width) & (ys >= 0) & (ys < height)
    coverage = float(np.mean(visible))
    if not np.any(visible):
        return coverage, 0.0
    support = float(np.mean(edge_band[ys[visible], xs[visible]] > 0))
    return coverage, support


def detect_valves(image: np.ndarray, min_radius: int = 35,
                  max_radius: int = 0, min_score: float = 0.65,
                  max_detections: int = 10) -> List[ValveDetection]:
    """Return one well-supported wheel circle, or none if ambiguous.

    Search starts with a strict Hough vote threshold and gradually relaxes it.
    Large enclosure circles are excluded by the radius bound; an accepted
    circle also needs edge support around most of its circumference.
    """
    if image is None or image.size == 0 or max_detections < 1:
        return []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (7, 7), 1.5)
    height, width = gray.shape[:2]
    min_radius = max(1, int(min_radius))
    if max_radius <= 0:
        max_radius = max(min_radius + 1, min(height, width) // 4)
    max_radius = int(max_radius)
    if max_radius <= min_radius:
        return []

    edges = cv2.Canny(blurred, 70, 160)
    edge_band = cv2.dilate(edges, np.ones((9, 9), dtype=np.uint8))
    for votes in range(70, 24, -5):
        circles = cv2.HoughCircles(
            blurred, cv2.HOUGH_GRADIENT, dp=1.2,
            minDist=max(30, min(height, width) // 10),
            param1=100, param2=votes,
            minRadius=min_radius, maxRadius=max_radius,
        )
        if circles is None:
            continue
        accepted = []
        for cx, cy, radius in circles[0]:
            coverage, support = _circumference_support(edge_band, cx, cy, radius)
            if coverage < 0.9 or support < min_score:
                continue
            r = int(round(radius))
            x, y, w, h = _clip_box(
                int(round(cx)) - r, int(round(cy)) - r,
                2 * r, 2 * r, image.shape,
            )
            accepted.append(ValveDetection(x, y, w, h, support))
        if len(accepted) == 1:
            return accepted
        if len(accepted) > 1:
            # No semantic cue to decide which of several strong circles is the
            # valve. Publishing no target is safer than arbitrarily picking one.
            return []
    return []


class ValveTracker:
    """Track one circle across frames without publishing stale coordinates.

    A recent detection narrows the next search to a local region and a nearby
    radius range. If that fails, a unique full-frame circle can reacquire the
    target. A large jump is rejected while the previous track is still fresh.
    """

    def __init__(self, min_radius: int = 35, max_radius: int = 160,
                 min_score: float = 0.65, max_gap_s: float = 0.8):
        self.min_radius = int(min_radius)
        self.max_radius = int(max_radius)
        self.min_score = float(min_score)
        self.max_gap_s = float(max_gap_s)
        self._center = None
        self._radius = None
        self._last_seen = None

    def reset(self):
        self._center = None
        self._radius = None
        self._last_seen = None

    @staticmethod
    def _geometry(item: ValveDetection):
        return (item.x + item.width / 2.0,
                item.y + item.height / 2.0,
                min(item.width, item.height) / 2.0)

    def _accept(self, item: ValveDetection, image_shape, now: float,
                fresh: bool) -> List[ValveDetection]:
        cx, cy, radius = self._geometry(item)
        if fresh:
            alpha = 0.7  # smooth pixel jitter without lagging far behind motion
            cx = (1.0 - alpha) * self._center[0] + alpha * cx
            cy = (1.0 - alpha) * self._center[1] + alpha * cy
            radius = (1.0 - alpha) * self._radius + alpha * radius
        self._center = (cx, cy)
        self._radius = radius
        self._last_seen = now
        r = max(1, int(round(radius)))
        x, y, w, h = _clip_box(
            int(round(cx)) - r, int(round(cy)) - r, 2 * r, 2 * r,
            image_shape,
        )
        return [ValveDetection(x, y, w, h, item.score)]

    def _near_previous(self, item: ValveDetection, now: float) -> bool:
        cx, cy, radius = self._geometry(item)
        distance = math.hypot(cx - self._center[0], cy - self._center[1])
        elapsed = max(0.0, now - self._last_seen)
        max_step = min(max(50.0, 1.15 * self._radius),
                       max(18.0, 260.0 * elapsed))
        return (distance <= max_step
                and 0.82 * self._radius <= radius <= 1.22 * self._radius)

    def update(self, image: np.ndarray, now: float = None) -> List[ValveDetection]:
        """Return a current-frame circle only; an undetected frame returns []."""
        if image is None or image.size == 0:
            return []
        if now is None:
            now = time.monotonic()
        fresh = (self._last_seen is not None
                 and 0.0 <= now - self._last_seen <= self.max_gap_s)
        height, width = image.shape[:2]

        if fresh:
            cx, cy = self._center
            margin = max(100, int(round(2.5 * self._radius)))
            x0, x1 = max(0, int(cx) - margin), min(width, int(cx) + margin + 1)
            y0, y1 = max(0, int(cy) - margin), min(height, int(cy) + margin + 1)
            # The wheel has smaller concentric features. Restrict per-frame
            # radius changes so tracking cannot jump from the outer rim onto
            # an inner hub circle when contrast or motion blur changes.
            local_min = max(self.min_radius, int(0.82 * self._radius))
            local_max = int(1.22 * self._radius)
            if self.max_radius > 0:
                local_max = min(self.max_radius, local_max)
            if local_max > local_min and x1 > x0 and y1 > y0:
                local = detect_valves(
                    image[y0:y1, x0:x1], local_min, local_max,
                    self.min_score, 1,
                )
                if local:
                    item = local[0]
                    item = ValveDetection(item.x + x0, item.y + y0,
                                          item.width, item.height, item.score)
                    if self._near_previous(item, now):
                        return self._accept(item, image.shape, now, fresh=True)

        global_result = detect_valves(
            image, self.min_radius, self.max_radius, self.min_score, 1,
        )
        if global_result:
            item = global_result[0]
            if not fresh or self._near_previous(item, now):
                return self._accept(item, image.shape, now, fresh=fresh)
        if not fresh:
            self.reset()
        return []
