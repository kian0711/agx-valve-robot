import math
import unittest
from types import SimpleNamespace as NS
from valve_detector.saved_pose import validate_path


class PoseSpeedTests(unittest.TestCase):
    def trajectory(self, duration, velocity, acceleration):
        names = [f'joint{i}' for i in range(1, 8)]
        def point(t, q):
            return NS(time_from_start=NS(sec=t, nanosec=0), positions=[q]*7,
                      velocities=[math.radians(velocity)]*7,
                      accelerations=[math.radians(acceleration)]*7)
        return NS(joint_names=names, points=[point(0, 0), point(duration, .5)])

    def check_path(self, tr):
        names = tr.joint_names
        return validate_path(tr, dict.fromkeys(names, .5),
                             dict.fromkeys(names, 0), dict.fromkeys(names, (-2, 2)))

    def test_threefold_speed_with_correct_acceleration(self):
        # Old limits would stretch this 10 s trajectory to 30 s.
        _, seconds, scale = self.check_path(self.trajectory(10, 9, 27))
        self.assertAlmostEqual(seconds * scale, 10)

    def test_excess_speed_still_slows_trajectory(self):
        _, seconds, scale = self.check_path(self.trajectory(10, 18, 108))
        self.assertAlmostEqual(seconds * scale, 20)

    def test_bad_start_still_rejected(self):
        tr = self.trajectory(10, 9, 27)
        tr.points[0].positions[0] = .02
        with self.assertRaises(ValueError):
            self.check_path(tr)


if __name__ == '__main__':
    unittest.main()
