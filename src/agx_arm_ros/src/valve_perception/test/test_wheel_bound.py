"""Necessary-condition checks for the optional red sample bound."""
from pathlib import Path
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from valve_perception import detector as d


class WheelBoundTest(unittest.TestCase):
    def test_multiple_threads_keep_all_opencv_vote_levels(self):
        self.addCleanup(cv2.setNumThreads, cv2.getNumThreads())
        cv2.setNumThreads(2)
        self.assertGreater(cv2.getNumThreads(), 1)
        image = np.zeros((230, 640), np.uint8)
        if d._vote_levels is not None:
            self.assertIsNone(d._vote_levels(image, 70))
        circle = np.array([[[90., 90., 40.]]], np.float32)
        with patch.object(d, "_vote_levels") as dense, \
                patch.object(cv2, "HoughCircles", return_value=circle) as hough:
            levels = list(d._hough_candidates(image, 35, 160))
        dense.assert_not_called()
        self.assertEqual([call.kwargs["param2"] for call in hough.call_args_list],
                         list(range(70, 24, -5)))
        self.assertEqual(len(levels), 10)

    def test_unsupported_or_failed_proof_resumes_hough(self):
        image = np.zeros((100, 128, 3), np.uint8)
        image[88:93, 50:54] = (0, 0, 255)
        circle = np.array([[[50., 50., 40.]]], np.float32)
        for failure in (None, RuntimeError("unavailable")):
            with patch.object(d, "_excludes", side_effect=failure, return_value=False), \
                    patch.object(cv2, "HoughCircles", return_value=circle) as hough, \
                    patch.object(d, "_vote_levels", None):
                self.assertEqual(d.detect_valves(image, 35, 160, .65), [])
                self.assertEqual(hough.call_count, 10)

    def test_other_radius_and_early_return_unchanged(self):
        image = np.full((128, 128, 3), (0, 0, 255), np.uint8)
        circle = np.array([[[60., 60., 40.]]], np.float32)
        hit = d.ValveDetection(20, 20, 80, 80, 1.)
        with patch.object(d, "_no_possible_wheel") as bound, \
                patch.object(cv2, "HoughCircles", return_value=circle), \
                patch.object(d, "_evaluate_circle", return_value=hit) as evaluate:
            self.assertEqual(d.detect_valves(image, 35, 160, .65), [hit])
            evaluate.return_value = None
            self.assertEqual(d.detect_valves(image, 36, 160, .65), [])
            bound.assert_not_called()


@unittest.skipUnless(d._excludes is not None and cv2.__version__ == "4.5.4",
                     "optional wheel bound unavailable")
class NativeWheelBoundTest(unittest.TestCase):
    def setUp(self):
        # Match ValveDetectorNode without leaking process-wide state to other tests.
        self.addCleanup(cv2.setNumThreads, cv2.getNumThreads())
        cv2.setNumThreads(1)

    def test_sparse_red_at_fractional_centers_always_survives(self):
        rng = np.random.default_rng(735)
        for r in (35., 35.5, 48.375, 73., 118.5, 160.):
            pad = 1.03 * r
            for cx, cy in ((pad - .499999, pad), (639.499999 - pad, 479.499999 - pad),
                           (320.5, 240.5), (318.125, 238.875)):
                mask = np.zeros((480, 640), bool)
                scaled = d._INTERIOR_RADII * r
                x = np.rint(cx + scaled * d._WHEEL_COS).astype(int)
                y = np.rint(cy + scaled * d._WHEEL_SIN).astype(int)
                # Only 11 angular columns. Every other pixel can be non-red.
                columns = (np.arange(11) + rng.integers(72)) % 72
                mask[y[:, columns], x[:, columns]] = True
                self.assertFalse(d._no_possible_wheel(mask), (cx, cy, r))

    def test_motor_and_positive_fixtures(self):
        folder = Path(__file__).resolve().parents[2] / "valve_detector" / "test"
        for scene, top in (("regression", 250), ("offset", 220)):
            frame = cv2.imread(str(folder / f"valve_scene_{scene}.jpg"))
            red = d._red_mask(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV))
            self.assertFalse(d._no_possible_wheel(red))
            self.assertTrue(red[top:].any())
            self.assertEqual(d._no_possible_wheel(red[top:]), scene == "offset")
            if d._vote_levels is None:
                self.assertEqual(d.detect_valves(frame[top:], 35, 160, .65), [])
                continue
            with patch.object(d, "_vote_levels", wraps=d._vote_levels) as dense:
                self.assertEqual(d.detect_valves(frame[top:], 35, 160, .65), [])
                if scene == "offset":
                    dense.assert_not_called()
                else:
                    dense.assert_called_once()
                    self.assertEqual(dense.call_args.args[1], 65)

    def test_ordered_overlap_and_every_lower_level(self):
        if d._vote_levels is None:
            self.skipTest("native vote extension unavailable")
        folder = Path(__file__).resolve().parents[2] / "valve_detector" / "test"
        for scene, top in (("regression", 250), ("offset", 220)):
            frame = cv2.imread(str(folder / f"valve_scene_{scene}.jpg"))[top:]
            blurred = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (7, 7), 1.5)
            levels = d._vote_levels(blurred, 70)
            self.assertIsNotNone(levels)
            self.assertEqual(len(levels), 10)
            for votes, circles in zip(range(70, 24, -5), levels):
                expected = cv2.HoughCircles(blurred, cv2.HOUGH_GRADIENT, 1.2, 30,
                                            param1=100, param2=votes,
                                            minRadius=35, maxRadius=160)
                if expected is None:
                    self.assertEqual(len(circles), 0)
                else:
                    np.testing.assert_array_equal(circles, expected[0])
