"""On-demand, score-ranked average of recent camera-frame XYZ detections."""

from collections import deque
from dataclasses import dataclass
import math
import time


@dataclass(frozen=True)
class XYZSample:
    received_at: float
    score: float
    x: float
    y: float
    z: float
    pixel_x: float
    pixel_y: float
    frame_id: str


class TopScoreXYZWindow:
    def __init__(self, window_s=3.0, top_fraction=0.20,
                 min_valid_samples=10, max_latest_age_s=0.5,
                 max_pixel_span_px=25.0):
        self.window_s = float(window_s)
        self.top_fraction = float(top_fraction)
        self.min_valid_samples = int(min_valid_samples)
        self.max_latest_age_s = float(max_latest_age_s)
        self.max_pixel_span_px = float(max_pixel_span_px)
        self._samples = deque()

    def _prune(self, now):
        while self._samples and self._samples[0].received_at < now - self.window_s:
            self._samples.popleft()

    def add(self, score, xyz, now=None):
        """Keep only finite, positive-depth samples from a known frame."""
        if now is None:
            now = time.monotonic()
        try:
            sample = XYZSample(
                received_at=float(now), score=float(score),
                x=float(xyz['x']), y=float(xyz['y']), z=float(xyz['z']),
                pixel_x=float(xyz['pixel_x']), pixel_y=float(xyz['pixel_y']),
                frame_id=str(xyz['frame_id']),
            )
        except (KeyError, TypeError, ValueError):
            return False
        values = (sample.received_at, sample.score, sample.x, sample.y,
                  sample.z, sample.pixel_x, sample.pixel_y)
        if (not all(math.isfinite(value) for value in values)
                or not 0.0 <= sample.score <= 1.0
                or sample.z <= 0.0 or not sample.frame_id):
            return False
        self._samples.append(sample)
        self._prune(sample.received_at)
        return True

    def query(self, now=None):
        """Return (result, None), or (None, reason) if XYZ is not usable."""
        if now is None:
            now = time.monotonic()
        self._prune(now)
        eligible = [s for s in self._samples if s.received_at <= now]
        if not eligible:
            return None, 'no_valid_xyz_in_last_3s'
        newest = max(eligible, key=lambda s: s.received_at)
        if now - newest.received_at > self.max_latest_age_s:
            return None, 'latest_xyz_is_stale'
        eligible = [s for s in eligible if s.frame_id == newest.frame_id]
        if len(eligible) < self.min_valid_samples:
            return None, 'insufficient_valid_xyz_samples'

        count = max(2, math.ceil(len(eligible) * self.top_fraction))
        selected = sorted(
            eligible, key=lambda s: (s.score, s.received_at), reverse=True,
        )[:count]
        # If the target moved during the window, averaging even the highest
        # scores could return a point that is not the current valve center.
        pixel_span = max(
            max(s.pixel_x for s in eligible) - min(s.pixel_x for s in eligible),
            max(s.pixel_y for s in eligible) - min(s.pixel_y for s in eligible),
        )
        if pixel_span > self.max_pixel_span_px:
            return None, 'target_moved_during_3s_window'

        mean = {axis: sum(getattr(s, axis) for s in selected) / count
                for axis in ('x', 'y', 'z', 'pixel_x', 'pixel_y')}
        std = {
            axis: math.sqrt(sum(
                (getattr(s, axis) - mean[axis]) ** 2 for s in selected
            ) / count)
            for axis in ('x', 'y', 'z')
        }
        return {
            'x': mean['x'], 'y': mean['y'], 'z': mean['z'],
            'frame_id': newest.frame_id,
            'pixel_x': mean['pixel_x'], 'pixel_y': mean['pixel_y'],
            'xyz_std_m': std,
            'pixel_span_px': pixel_span,
            'valid_samples': len(eligible),
            'selected_samples': count,
            'score_min': min(s.score for s in selected),
            'score_max': max(s.score for s in selected),
            'latest_age_s': now - newest.received_at,
            'window_s': self.window_s,
            'top_fraction': self.top_fraction,
        }, None
