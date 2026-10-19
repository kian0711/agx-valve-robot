import math
import unittest

from math3d import angle_between_degrees, multiply, position_distance, rotate_about_base_axis, rpy_degrees


class QuaternionTests(unittest.TestCase):
    def test_base_axis_jog_and_rpy(self):
        identity = (0.0, 0.0, 0.0, 1.0)
        yaw = rotate_about_base_axis(identity, 2, 5.0)
        self.assertAlmostEqual(rpy_degrees(yaw)[2], 5.0, places=6)
        self.assertAlmostEqual(angle_between_degrees(identity, yaw), 5.0, places=6)

    def test_composition_and_sign_invariance(self):
        identity = (0.0, 0.0, 0.0, 1.0)
        half_turn = rotate_about_base_axis(identity, 0, 180.0)
        full_turn = multiply(half_turn, half_turn)
        self.assertAlmostEqual(angle_between_degrees(identity, full_turn), 0.0, places=6)
        self.assertAlmostEqual(angle_between_degrees(half_turn, tuple(-x for x in half_turn)), 0.0)

    def test_position_distance_is_in_metres(self):
        self.assertAlmostEqual(position_distance((0, 0, 0), (0.01, 0.01, 0)), math.sqrt(2) * 0.01)


if __name__ == "__main__":
    unittest.main()
