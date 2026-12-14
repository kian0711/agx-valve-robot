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

    def test_batch_matches_scalar_with_partial_and_invisible_circles(self):
        rng = np.random.default_rng(704)
        edges = rng.integers(0, 2, (113, 320), dtype=np.uint8)[:, ::2]
        circles = rng.uniform([0, 0, 35], [160, 113, 160], size=(75, 3))
        circles[:3] = [(80.5, 56.5, 35.5), (0, 0, 40), (80, 50, 200)]
        expected = [detector._circumference_support(edges, *row) for row in circles]
        actual = np.column_stack(detector._batch_support(edges, circles))
        np.testing.assert_array_equal(actual, expected)

    def test_rejections_cached_across_votes_but_not_frames(self):
        image = np.full((180, 180, 3), (0, 0, 255), np.uint8)
        # Two distinct centres sharing a rounded key must still be evaluated.
        raw = np.array([[[90.01, 90, 40], [90.02, 90, 40]]], np.float32)
        with patch.object(cv2, 'HoughCircles', return_value=raw), \
                patch.object(detector, '_evaluate_circle', return_value=None) as evaluate:
            for _ in range(2):
                self.assertEqual(detector.detect_valves(image), [])
            self.assertEqual(evaluate.call_count, 4)

    def test_duplicate_success_remains_ambiguous(self):
        image = np.full((180, 180, 3), (0, 0, 255), np.uint8)
        raw = np.array([[[90, 90, 40], [90, 90, 40]]], np.float32)
        hit = detector.ValveDetection(50, 50, 80, 80, 1.0)
        with patch.object(cv2, 'HoughCircles', return_value=raw), \
                patch.object(detector, '_evaluate_circle', return_value=hit) as evaluate:
            self.assertEqual(detector.detect_valves(image), [])
            evaluate.assert_called_once()

    def test_refinement_matches_scalar_max_with_ties_and_radius_limits(self):
        edges = np.ones((256, 256), dtype=np.uint8)
        for radius in (35.0, 55.5, 80.0):
            delta = min(8.0, radius * 0.1)
            offsets = (-delta, -delta / 2, 0, delta / 2, delta)
            expected = max(
                (1.0, -(dx*dx + dy*dy + dr*dr), 128+dx, 128+dy, radius+dr)
                for dx in offsets for dy in offsets for dr in (-delta / 2, 0, delta / 2)
                if 35 <= radius + dr <= 80 and (dx or dy)
            )

            def structure(image, x, y, r, features, hub_cache):
                return x != 128 or y != 128

            with patch.object(detector, '_handwheel_structure', side_effect=structure):
                actual = detector._refine_circle(
                    None, None, edges, (128, 128, radius), 35, 80, 0.65, {})
            self.assertEqual(actual, expected)

    def test_hub_cache_uses_integer_center_not_radius(self):
        image = np.zeros((180, 180, 3), np.uint8)
        cache = {}
        with patch.object(detector, '_metallic_hub', return_value=False) as hub:
            for x, r in [(90.1, 40), (90.9, 42), (91.1, 42)]:
                self.assertFalse(detector._handwheel_structure(image, x, 90, r, hub_cache=cache))
            self.assertEqual(hub.call_count, 2)
