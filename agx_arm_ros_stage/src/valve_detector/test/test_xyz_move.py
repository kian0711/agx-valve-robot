import unittest
from valve_detector.xyz_move import xyz_target,xyz_absolute_target

class XYZTests(unittest.TestCase):
    def test_absolute_position_is_not_an_increment(self):
        target,duration,_=xyz_absolute_target([.1,.2,.3],[0,0,0,1],[103,196,300],2)
        self.assertEqual(target['p'],[.103,.196,.3]);self.assertEqual(duration,2.5)
    def test_absolute_target_respects_move_distance(self):
        with self.assertRaises(ValueError):xyz_absolute_target([.1,.2,.3],[0,0,0,1],[200,200,300],5)
    def test_absolute_zero_coordinate_is_valid(self):
        target,_,_=xyz_absolute_target([.001,0,.3],[0,0,0,1],[0,0,300],5)
        self.assertEqual(target['p'],[0,0,.3])
    def test_combined_axes_and_speed(self):
        target,duration,tolerance=xyz_target([.1,.2,.3],[0,0,0,1],[3,-4,0],2)
        for actual,expected in zip(target['p'],[.103,.196,.3]):self.assertAlmostEqual(actual,expected)
        self.assertEqual(target['q'],[0,0,0,1])
        self.assertEqual(duration,2.5);self.assertEqual(tolerance,.00125)
    def test_aggregate_limit(self):
        with self.assertRaises(ValueError):xyz_target([0,0,0],[0,0,0,1],[40,40,0],5)
    def test_zero_and_invalid_inputs(self):
        for delta in ([0,0,0],[float('nan'),0,0],[float('inf'),0,0]):
            with self.assertRaises(ValueError):xyz_target([0,0,0],[0,0,0,1],delta,5)
    def test_speed_and_duration_limits(self):
        for speed in (0,11,float('nan')):
            with self.assertRaises(ValueError):xyz_target([0,0,0],[0,0,0,1],[1,0,0],speed)
        with self.assertRaises(ValueError):xyz_target([0,0,0],[0,0,0,1],[50,0,0],1)
    def test_small_moves_require_precise_feedback(self):
        _,_,tolerance=xyz_target([0,0,0],[0,0,0,1],[1,0,0],5)
        self.assertEqual(tolerance,.00025)

if __name__=='__main__':unittest.main()
