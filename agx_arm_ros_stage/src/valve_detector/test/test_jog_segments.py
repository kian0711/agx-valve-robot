"""Exercise segment sizing and watchdogs without creating ROS/hardware nodes."""
import math
import time
import unittest
from types import SimpleNamespace
from valve_detector.arm_bridge import Bridge, orientation_distance, validate_jog_steps, joint_target, JOINT_LIMITS


class SegmentStub:
    _plan_hold_trajectory = Bridge._plan_hold_trajectory

    def __init__(self, axis=0):
        self.hold_active = True
        self.hold_joint_name = None
        self.busy = None
        self.hold_seq = 1
        self.hold_axis = axis
        self.hold_direction = 1
        self.hold_speed_mm_s = 5.
        self.hold_speed_deg_s = 3.
        self.hold_step_mm = 2.
        self.hold_step_deg = .5
        self.hold_started_at = self.hold_heartbeat_at = time.monotonic()
        self.hold_origin_p = [0., 0., .3]
        self.hold_origin_q = [0., 0., 0., 1.]
        self.tcp = SimpleNamespace(pose=SimpleNamespace(position=SimpleNamespace(x=0.,y=0.,z=.3),
                                  orientation=SimpleNamespace(x=0.,y=0.,z=0.,w=1.)))
        self.command = None
        self.stopped = None

    def _healthy(self):
        pass

    def plan_target(self, command):
        self.command = command
        self.busy = 'planning'

    def _stop(self, message):
        self.stopped = message
        self.hold_active = False


class SegmentTests(unittest.TestCase):
    def test_joint_step_only_changes_selected_joint(self):
        angles = {k: (lo+hi)/2 for k,(lo,hi) in JOINT_LIMITS.items()}
        target = joint_target(angles,'joint3',1,1.)
        for k in angles:
            self.assertAlmostEqual(target[k]-angles[k], math.radians(1) if k=='joint3' else 0.)

    def test_joint_limits_and_bad_steps_rejected(self):
        angles = {k:(lo+hi)/2 for k,(lo,hi) in JOINT_LIMITS.items()}
        angles['joint1'] = JOINT_LIMITS['joint1'][1]
        with self.assertRaises(ValueError): joint_target(angles,'joint1',1,1.)
        for value in [0,6,float('nan')]:
            with self.assertRaises(ValueError): joint_target(angles,'joint3',1,value)

    def test_selected_steps_are_used(self):
        node = SegmentStub()
        node.hold_step_mm = .5
        node._plan_hold_trajectory()
        self.assertAlmostEqual(node.command['target']['p'][0], .0005)
        node = SegmentStub(3)
        node.hold_step_deg = 1.2
        node._plan_hold_trajectory()
        self.assertAlmostEqual(math.degrees(orientation_distance(node.command['target']['q'], node.hold_origin_q)), 1.2)

    def test_invalid_steps_are_rejected(self):
        for mm, deg in [(0,.5), (6,.5), (2,0), (2,3), (float('nan'),.5), (2,float('inf'))]:
            with self.assertRaises(ValueError):
                validate_jog_steps(mm, deg)

    def test_translation_is_two_mm(self):
        node = SegmentStub()
        node._plan_hold_trajectory()
        self.assertAlmostEqual(node.command['target']['p'][0], .002)
        self.assertAlmostEqual(node.hold_segment_duration, .4)

    def test_rotation_is_half_degree(self):
        node = SegmentStub(3)
        node._plan_hold_trajectory()
        angle = orientation_distance(node.command['target']['q'], node.hold_origin_q)
        self.assertAlmostEqual(math.degrees(angle), .5)

    def test_overall_cap_stops(self):
        node = SegmentStub()
        node.tcp.pose.position.x = .03
        node._plan_hold_trajectory()
        self.assertIsNone(node.command)
        self.assertFalse(node.hold_active)

    def test_expired_heartbeat_does_not_plan(self):
        node = SegmentStub()
        node.hold_heartbeat_at -= 1
        node._plan_hold_trajectory()
        self.assertIsNone(node.command)
        self.assertFalse(node.hold_active)

    def test_time_cap_does_not_plan(self):
        node = SegmentStub()
        node.hold_started_at -= 26
        node._plan_hold_trajectory()
        self.assertIsNone(node.command)
        self.assertFalse(node.hold_active)


if __name__ == '__main__':
    unittest.main()
