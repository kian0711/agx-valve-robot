import unittest
import numpy as np
from valve_detector.handeye_coordinates import (
    TRANSLATION, QUATERNION, rigid_transform, camera_point_to_base, StableArmWindow)


class CoordinatesTests(unittest.TestCase):
    def test_calibrated_origin_and_transform_direction(self):
        np.testing.assert_allclose(camera_point_to_base([0, 0, 0], np.eye(4), np.eye(4)), TRANSLATION)
        base = rigid_transform([1, 2, 3], [0, 0, np.sqrt(.5), np.sqrt(.5)])
        result = camera_point_to_base([0, 0, 0], base, np.eye(4))
        np.testing.assert_allclose(result, [1-TRANSLATION[1], 2+TRANSLATION[0], 3+TRANSLATION[2]])

    def test_optical_axis_and_offset_are_applied(self):
        optical = rigid_transform([.1, .2, .3], [0, 0, 0, 1])
        result = camera_point_to_base([0, 0, 1], np.eye(4), optical)
        handeye = rigid_transform(TRANSLATION, QUATERNION)
        np.testing.assert_allclose(result, handeye[:3, :3] @ [.1, .2, 1.3] + handeye[:3, 3])

    def test_reject_invalid_numbers(self):
        with self.assertRaises(ValueError):
            camera_point_to_base([0, np.nan, 1], np.eye(4), np.eye(4))
        with self.assertRaises(ValueError):
            rigid_transform([0, 0, 0], [0, 0, 0, 0])

    def window(self):
        w = StableArmWindow()
        for i in range(41): w.add([0.]*7, True, i/10)
        return w

    def test_still_window_is_accepted(self):
        self.assertEqual(self.window().check(3.3, 4), (0.,)*7)

    def test_motion_stale_feedback_and_missing_history_are_rejected(self):
        w = self.window();w.add([.01]*7, True, 4.1)
        with self.assertRaises(ValueError): w.check(3.3, 4.1)
        with self.assertRaises(ValueError): self.window().check(3.3, 5)
        w = self.window();w.add([], False, 4.1)
        with self.assertRaises(ValueError): w.check(3.3, 4.1)
        w = StableArmWindow();w.add([0.]*7, True, 4)
        with self.assertRaises(ValueError): w.check(3.3, 4)

    def test_feedback_gap_is_rejected(self):
        w=StableArmWindow()
        for i in range(41):
            if i not in range(20, 25): w.add([0.]*7, True, i/10)
        with self.assertRaises(ValueError): w.check(3.3, 4)


if __name__ == '__main__': unittest.main()
