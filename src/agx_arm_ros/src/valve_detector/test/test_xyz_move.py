import unittest
from types import SimpleNamespace
from valve_detector.xyz_move import xyz_target,xyz_absolute_target,validate_xyz_joint_path

class XYZTests(unittest.TestCase):
    def test_absolute_position_is_not_an_increment(self):
        target,duration,_=xyz_absolute_target([.1,.2,.3],[0,0,0,1],[103,196,300],2)
        self.assertEqual(target['p'],[.103,.196,.3]);self.assertEqual(duration,2.5)
    def test_absolute_target_allows_more_than_50mm(self):
        target,duration,_=xyz_absolute_target([.1,.2,.3],[0,0,0,1],[200,200,300],1)
        self.assertEqual(target['p'],[.2,.2,.3]);self.assertEqual(duration,100)
    def test_absolute_zero_coordinate_is_valid(self):
        target,_,_=xyz_absolute_target([.001,0,.3],[0,0,0,1],[0,0,300],5)
        self.assertEqual(target['p'],[0,0,.3])
    def test_combined_axes_and_speed(self):
        target,duration,tolerance=xyz_target([.1,.2,.3],[0,0,0,1],[3,-4,0],2)
        for actual,expected in zip(target['p'],[.103,.196,.3]):self.assertAlmostEqual(actual,expected)
        self.assertEqual(target['q'],[0,0,0,1])
        self.assertEqual(duration,2.5);self.assertEqual(tolerance,.00125)
    def test_combined_move_beyond_old_limit(self):
        target,duration,_=xyz_target([0,0,0],[0,0,0,1],[40,40,0],1)
        self.assertEqual(target['p'],[.04,.04,0]);self.assertGreater(duration,25)
    def test_zero_and_invalid_inputs(self):
        for delta in ([0,0,0],[float('nan'),0,0],[float('inf'),0,0]):
            with self.assertRaises(ValueError):xyz_target([0,0,0],[0,0,0,1],delta,5)
    def test_speed_and_duration_limits(self):
        for speed in (0,-1,True,float('inf'),float('nan')):
            with self.assertRaises(ValueError):xyz_target([0,0,0],[0,0,0,1],[1,0,0],speed)
        _,fast_duration,_=xyz_target([0,0,0],[0,0,0,1],[11,0,0],11)
        self.assertEqual(fast_duration,1)
        _,duration,_=xyz_target([0,0,0],[0,0,0,1],[50,0,0],1)
        self.assertEqual(duration,50)
    def test_small_moves_require_precise_feedback(self):
        _,_,tolerance=xyz_target([0,0,0],[0,0,0,1],[1,0,0],5)
        self.assertEqual(tolerance,.00025)

    def test_long_continuous_joint_path_keeps_limits(self):
        limits={'joint1':(-1,1)}
        path=SimpleNamespace(joint_names=['joint1'],points=[SimpleNamespace(positions=[i*.01]) for i in range(61)])
        validate_xyz_joint_path(path,limits)
        path.points[-1].positions=[1.1]
        with self.assertRaises(ValueError):validate_xyz_joint_path(path,limits)

    def test_ik_jump_is_still_rejected(self):
        path=SimpleNamespace(joint_names=['joint1'],points=[SimpleNamespace(positions=[0]),SimpleNamespace(positions=[.2])])
        with self.assertRaises(ValueError):validate_xyz_joint_path(path,{'joint1':(-1,1)})

if __name__=='__main__':unittest.main()
