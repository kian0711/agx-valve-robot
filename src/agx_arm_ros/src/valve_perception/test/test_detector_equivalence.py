"""Regression checks for the detector's mask, rejection and sampling paths."""
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from valve_perception import detector


class DetectorEquivalenceTests(unittest.TestCase):
    def test_red_mask_preserves_strict_thresholds_and_fractions(self):
        hsv = np.array([[(h, s, v) for s in (80, 81) for v in (60, 61)]
                        for h in (0, 11, 12, 170, 171, 179)], dtype=np.uint8)
        for pixels in (hsv, hsv[:, ::2], hsv.astype(np.float32) + 0.5):
            h, s, v = cv2.split(pixels)
            expected = ((h < 12) | (h > 170)) & (s > 80) & (v > 60)
            actual = detector._red_mask(pixels)
            self.assertEqual(actual.dtype, np.bool_)
            np.testing.assert_array_equal(actual, expected)

    def test_skip_search_only_when_red_is_absent(self):
        image = np.zeros((240, 320, 3), dtype=np.uint8)
        with patch.object(cv2, 'HoughCircles', return_value=None) as hough:
            self.assertEqual(detector.detect_valves(image), [])
            hough.assert_not_called()
            image[0, 0] = (0, 0, 255)
            self.assertEqual(detector.detect_valves(image), [])
            self.assertTrue(hough.called)

    def test_empty_local_mask_still_searches_full_frame(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        image[0, 0] = (0, 0, 255)
        tracker = detector.ValveTracker()
        previous = detector.ValveDetection(280, 200, 80, 80, 1.0)
        tracker._accept(previous, image.shape, now=1.0, fresh=False)
        with patch.object(cv2, 'HoughCircles', return_value=None) as hough:
            self.assertEqual(tracker.update(image, now=1.1), [])
            self.assertTrue(hough.called)
            for call in hough.call_args_list:
                self.assertEqual(call.args[0].shape, image.shape[:2])

    def test_edge_support_matches_original_sampling_at_borders(self):
        edges = np.random.default_rng(44).integers(0, 2, (160, 160), dtype=np.uint8)
        angles = np.linspace(0, 2 * np.pi, 120, endpoint=False)
        for cx, cy, r in [(80.5, 79.5, 55), (8, 91, np.float32(38.5))]:
            x = np.rint(cx + r * np.cos(angles)).astype(int)
            y = np.rint(cy + r * np.sin(angles)).astype(int)
            valid = (x >= 0) & (x < 160) & (y >= 0) & (y < 160)
            expected = (valid.mean(), edges[y[valid], x[valid]].mean())
            self.assertEqual(detector._circumference_support(edges, cx, cy, r), expected)
