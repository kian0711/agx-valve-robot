"""Scene-specific spoked handwheel detector with explicit valve-body cues.

This detects circular geometry, not the semantic class of every valve. A high
score means the circumference has strong edge support, not VLM confidence.
"""

from dataclasses import dataclass
from typing import List, Tuple
import math
import time

import cv2
import numpy as np

try:
    from ._hough_levels import opencv_build, vote_levels as _vote_levels
    if opencv_build != cv2.getBuildInformation():
        _vote_levels = None
except ImportError:
    _vote_levels = None


try:
    from ._wheel_bound import excludes as _excludes
except ImportError:
    _excludes = None


def _unit_circle(count):
    angles = np.linspace(0.0, 2.0 * np.pi, count, endpoint=False)
    return np.cos(angles), np.sin(angles)


_EDGE_COS, _EDGE_SIN = _unit_circle(120)
_WHEEL_COS, _WHEEL_SIN = _unit_circle(72)
_INTERIOR_RADII = np.linspace(0.35, 0.75, 7)[:, None]
_OUTER_RADII = np.linspace(1.1, 1.8, 6)[:, None]
_RIM_RADII = np.linspace(0.8, 1.03, 5)[:, None]
_HUB_RADII = np.array([0.08, 0.16, 0.22, 0.28, 0.32])[:, None]


def _red_mask(hsv: np.ndarray) -> np.ndarray:
    """Keep the original strict HSV bounds and boolean occupancy ratios."""
    if hsv.dtype != np.uint8:
        h, s, v = cv2.split(hsv)
        return ((h < 12) | (h > 170)) & (s > 80) & (v > 60)
    low = cv2.inRange(hsv, (0, 81, 61), (11, 255, 255))
    high = cv2.inRange(hsv, (171, 81, 61), (255, 255, 255))
    return cv2.bitwise_or(low, high) != 0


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
    xs = np.rint(cx + radius * _EDGE_COS).astype(int)
    ys = np.rint(cy + radius * _EDGE_SIN).astype(int)
    height, width = edge_band.shape
    visible = (xs >= 0) & (xs < width) & (ys >= 0) & (ys < height)
    coverage = float(np.mean(visible))
    if not np.any(visible):
        return coverage, 0.0
    support = float(np.mean(edge_band[ys[visible], xs[visible]] > 0))
    return coverage, support


def _metallic_hub(image, x, y):
    patch = image[max(0, y - 2):y + 3, max(0, x - 2):x + 3]
    if not patch.size:
        return False
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    metallic = ((s < 70) | ((h >= 10) & (h <= 45))) & (v > 90)
    return metallic.mean() >= 0.6


def _handwheel_structure(image, cx, cy, radius, features=None, hub_cache=None):
    """Require a metallic hub, dark spoked wheel and red valve body."""
    # The 5x5 patch depends only on the integer centre, not the radius.
    center = (int(cx), int(cy))
    if hub_cache is None:
        hub_cache = {}
    if center not in hub_cache:
        hub_cache[center] = _metallic_hub(image, *center)
    if not hub_cache[center]:
        return False
    if features is None:
        red = _red_mask(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        red, gray = features

    def sample(field, radii, partial=False):
        # Preserve multiplication order at half-pixel rounding boundaries.
        scaled = radii * radius
        x = np.rint(cx + scaled * _WHEEL_COS).astype(int)
        y = np.rint(cy + scaled * _WHEEL_SIN).astype(int)
        h, w = field.shape
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        if valid.all():
            return field[y, x]
        if not partial or valid.mean() < 0.7:
            return None
        return np.where(valid, field[y.clip(0, h - 1), x.clip(0, w - 1)], 0)

    hub = sample(gray, _HUB_RADII)
    if hub is None or hub.mean() < 150 or (hub > 190).mean() < 0.25:
        return False
    interior = sample(red, _INTERIOR_RADII)
    if interior is None or interior.mean() < 0.15:
        return False
    outer = sample(red, _OUTER_RADII, partial=True)
    if outer is None or outer.mean() < 0.06:
        return False
    rim = sample(gray, _RIM_RADII)
    if rim is None or (rim < 110).mean() < 0.45:
        return False
    # Distinct red openings through the wheel must alternate with dark spokes.
    holes=interior.mean(axis=0)>.45
    # Reject tiny noise runs, then count circular groups.
    holes=holes & (np.roll(holes,1)|np.roll(holes,-1))
    groups=int(np.sum(holes & ~np.roll(holes,1)))
    return 2<=groups<=6 and .15<holes.mean()<.8


# Same search grid as the scalar loop, including the original centre.
_REFINEMENT_GRID = np.array([
    (dx, dy, dr)
    for dx in (-1, -0.5, 0, 0.5, 1)
    for dy in (-1, -0.5, 0, 0.5, 1)
    for dr in (-0.5, 0, 0.5)
])


def _batch_support(edge_band, circles):
    """Evaluate at most 75 circles, excluding off-image samples from support."""
    h, w = edge_band.shape
    cx, cy, radius = circles.T[..., None]
    xs = np.rint(cx + radius * _EDGE_COS).astype(np.intp)
    ys = np.rint(cy + radius * _EDGE_SIN).astype(np.intp)
    visible = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
    xs.clip(0, w - 1, out=xs)
    ys.clip(0, h - 1, out=ys)
    count = visible.sum(axis=1)
    hits = (visible & (edge_band[ys, xs] > 0)).sum(axis=1)
    return count / visible.shape[1], hits / np.maximum(count, 1)


_INTERIOR_OFFSETS = np.ascontiguousarray(np.stack(
    (_INTERIOR_RADII * _WHEEL_COS, _INTERIOR_RADII * _WHEEL_SIN),
    axis=-1).transpose(1, 0, 2))


def _no_possible_wheel(red):
    """An upper bound only. A possible wheel still needs every original check."""
    if _excludes is None or cv2.__version__ != '4.5.4':
        return False
    mask = red.view(np.uint8)
    try:
        return _excludes(cv2.integral(mask), _INTERIOR_OFFSETS, *cv2.boundingRect(mask))
    except (cv2.error, RuntimeError, ValueError, TypeError):
        return False


def _refine_circle(image, features, edge_band, circle, min_radius, max_radius,
                   min_score, hub_cache):
    delta = min(8.0, max(2.0, float(circle[2]) * 0.1))
    offsets = _REFINEMENT_GRID * delta
    circles = offsets + circle
    valid = (circles[:, 2] >= min_radius) & (circles[:, 2] <= max_radius)
    circles = circles[valid]
    coverage, support = _batch_support(edge_band, circles)
    indices = np.flatnonzero((coverage >= 0.9) & (support >= min_score))
    # Rank before checking material. First passing tuple equals the old max(),
    # including distance and coordinate tie breaks.
    penalty = -(offsets[valid] ** 2).sum(axis=1)
    ranked = [(float(support[i]), float(penalty[i]), *circles[i]) for i in indices]
    for candidate in sorted(ranked, reverse=True):
        if _handwheel_structure(image, *candidate[2:], features, hub_cache):
            return candidate
    return None


def _evaluate_circle(image, features, edge_band, circle, min_radius, max_radius,
                     min_score, refinement_cache, hub_cache, coverage, support):
    cx, cy, radius = circle
    if coverage < 0.9 or support < max(0.5, min_score - 0.15):
        return None
    if support < min_score or not _handwheel_structure(
            image, cx, cy, radius, features, hub_cache):
        red, _ = features
        height, width = red.shape
        x0, y0 = max(0, int(cx - radius)), max(0, int(cy - radius))
        x1, y1 = min(width, int(cx + radius) + 1), min(height, int(cy + radius) + 1)
        if red[y0:y1, x0:x1].mean() < 0.08:
            return None
        # Preserve the original 0.1 px refinement key independently of exact hits.
        key = tuple(round(float(value), 1) for value in circle)
        if key not in refinement_cache:
            refinement_cache[key] = _refine_circle(
                image, features, edge_band, circle, min_radius, max_radius,
                min_score, hub_cache)
        best = refinement_cache[key]
        if best is None:
            return None
        support, _, cx, cy, radius = best
    r = int(round(radius))
    box = _clip_box(int(round(cx)) - r, int(round(cy)) - r,
                    2 * r, 2 * r, image.shape)
    return ValveDetection(*box, support)


def _hough_candidates(blurred, min_radius, max_radius):
    """Keep the early exits, then reuse unsuppressed votes on verified builds."""
    min_dist = max(30, min(blurred.shape) // 10)
    # On short crops, repeated failed levels dominate. On full images
    # keep the old crossover so a second early hit stays inexpensive.
    first_reuse = 70 if min(blurred.shape) < 2 * max_radius else 45
    tried_reuse = False
    for votes in range(70, 24, -5):
        circles = cv2.HoughCircles(
            blurred, cv2.HOUGH_GRADIENT, dp=1.2, minDist=min_dist,
            param1=100, param2=votes, minRadius=min_radius, maxRadius=max_radius,
        )
        if circles is None:
            continue
        yield circles[0]
        # The caller resumed after rejecting this entire nonempty level.
        # Reconstruct lower levels once, verifying the ordered overlap first.
        if (not tried_reuse and 45 <= votes <= first_reuse and _vote_levels is not None
                and cv2.__version__ == '4.5.4'
                and (min_radius, max_radius) == (35, 160) and cv2.getNumThreads() == 1):
            tried_reuse = True
            try:
                levels = _vote_levels(blurred, votes)
            except (RuntimeError, ValueError, TypeError):
                levels = None
            if (levels is not None and len(levels) == (votes - 25) // 5 + 1
                    and np.array_equal(levels[0], circles[0])):
                yield from (level for level in levels[1:] if len(level))
                return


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
    min_radius = max(1, int(min_radius))
    if max_radius <= 0:
        max_radius = max(min_radius + 1, min(image.shape[:2]) // 4)
    max_radius = int(max_radius)
    if max_radius <= min_radius:
        return []

    red = _red_mask(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
    # Both interior and outer samples require red. An empty ROI still
    # falls back to full-frame search in ValveTracker.update.
    if not red.any():
        return []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (7, 7), 1.5)
    features = (red, gray)
    edges = cv2.Canny(blurred, 70, 160)
    edge_band = cv2.dilate(edges, np.ones((13, 13), dtype=np.uint8))
    # All caches are local to this frame and crop. Reuse computations across
    # vote levels, but never merge entries in a vote's ambiguity count.
    candidate_cache = {}
    refinement_cache = {}
    hub_cache = {}
    check_bound = (min_radius, max_radius) == (35, 160) and min(red.shape) < 2 * max_radius
    for candidates in _hough_candidates(blurred, min_radius, max_radius):
        keys = [tuple(raw) for raw in candidates]
        pending = list(dict.fromkeys(key for key in keys if key not in candidate_cache))
        for start in range(0, len(pending), len(_REFINEMENT_GRID)):
            batch = pending[start:start + len(_REFINEMENT_GRID)]
            if len(batch) == 1:
                scores = [_circumference_support(edge_band, *batch[0])]
            else:
                scores = zip(*_batch_support(edge_band, np.asarray(batch, dtype=float)))
            for circle, (coverage, support) in zip(batch, scores):
                candidate_cache[circle] = _evaluate_circle(
                    image, features, edge_band, circle, min_radius, max_radius,
                    min_score, refinement_cache, hub_cache, coverage, float(support))
        accepted = [candidate_cache[key] for key in keys if candidate_cache[key] is not None]
        if len(accepted) == 1:
            return accepted
        if len(accepted) > 1:
            # No semantic cue to decide which of several strong circles is the
            # valve. Publishing no target is safer than arbitrarily picking one.
            return []
        # Only after a nonempty level failed: preserve ordinary early hits.
        if check_bound:
            check_bound = False
            if _no_possible_wheel(red):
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


