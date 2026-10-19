import unittest

import cv2
import numpy as np

from valve_detector.detector import ValveTracker, detect_valves


class TestDetector(unittest.TestCase):
    def test_detects_round_target(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(image, (320, 240), 80, (180, 180, 180), 5)
        detections = detect_valves(image, min_radius=30, min_score=0.30)
        self.assertTrue(detections)
        self.assertEqual(len(detections[0].__dict__), 5)
        self.assertAlmostEqual(detections[0].x + detections[0].width / 2, 320, delta=8)
        self.assertAlmostEqual(detections[0].y + detections[0].height / 2, 240, delta=8)

    def test_rejects_oversized_enclosure_circle(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(image, (275, 95), 75, (180, 180, 180), 6)
        cv2.circle(image, (325, 260), 190, (100, 100, 100), 5)
        detections = detect_valves(image, min_radius=35, max_radius=120)
        self.assertEqual(len(detections), 1)
        self.assertAlmostEqual(detections[0].x + detections[0].width / 2, 275, delta=8)
        self.assertAlmostEqual(detections[0].y + detections[0].height / 2, 95, delta=8)

    def test_blank_image_has_no_detection(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        self.assertEqual(detect_valves(image), [])

    def test_tracks_moving_and_growing_circle(self):
        tracker = ValveTracker(min_radius=35, max_radius=160)
        for index in range(8):
            image = np.zeros((480, 640, 3), dtype=np.uint8)
            cx, cy, radius = 230 + 9 * index, 120 + 6 * index, 65 + 3 * index
            cv2.circle(image, (cx, cy), radius, (180, 180, 180), 6)
            found = tracker.update(image, now=0.1 * index)
            self.assertEqual(len(found), 1)
            self.assertAlmostEqual(found[0].x + found[0].width / 2, cx, delta=13)
            self.assertAlmostEqual(found[0].y + found[0].height / 2, cy, delta=13)

    def test_missing_frame_is_not_published_and_far_jump_is_rejected(self):
        tracker = ValveTracker(min_radius=35, max_radius=160)
        first = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(first, (140, 130), 65, (180, 180, 180), 6)
        self.assertEqual(len(tracker.update(first, now=0.0)), 1)
        self.assertEqual(tracker.update(np.zeros_like(first), now=0.1), [])
        far = np.zeros_like(first)
        cv2.circle(far, (500, 350), 65, (180, 180, 180), 6)
        self.assertEqual(tracker.update(far, now=0.2), [])
        self.assertEqual(len(tracker.update(far, now=1.0)), 1)

    def test_tracker_keeps_outer_rim_when_inner_circle_appears(self):
        tracker = ValveTracker(min_radius=35, max_radius=160)
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(image, (275, 150), 75, (180, 180, 180), 6)
        first = tracker.update(image, now=0.0)
        self.assertEqual(len(first), 1)
        cv2.circle(image, (275, 150), 50, (220, 220, 220), 6)
        second = tracker.update(image, now=0.1)
        self.assertEqual(len(second), 1)
        self.assertGreater(second[0].width / 2, 65)

    def test_rejects_implausible_one_frame_jump(self):
        tracker = ValveTracker(min_radius=35, max_radius=160)
        first = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.circle(first, (275, 150), 75, (180, 180, 180), 6)
        self.assertEqual(len(tracker.update(first, now=0.0)), 1)
        jumped = np.zeros_like(first)
        cv2.circle(jumped, (330, 150), 75, (180, 180, 180), 6)
        self.assertEqual(tracker.update(jumped, now=0.033), [])


if __name__ == '__main__':
    unittest.main()
