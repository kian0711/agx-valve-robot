"""Offline tests; no ROS node or hardware commands are created."""
import importlib.util
import pathlib
import sys
import time
import unittest
from types import SimpleNamespace as S
from unittest.mock import patch

import valve_detector
spec = importlib.util.spec_from_file_location('valve_detector.release_candidate', pathlib.Path(__file__).with_name('continuous_jog.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
ContinuousJog = module.ContinuousJog

class Base:
    def pump(self): pass
    def _stop(self, message): self.hold_active = False

class Probe(ContinuousJog, Base):
    def __init__(self):
        self.stop_verifying = True
        self.stop_check_started = 10.
        self.stop_stable_since = self.stop_anchor = None
        self.stop_fault_reported = False
        self.joints_at = self.status_at = 10.1
        self.arm_action_active = self.servo_driver_active = False
        self.stop_futures = []
        self.hold_seq = 1
        self.joints = S(name=[f'joint{i}' for i in range(1,8)], position=[0.]*7, velocity=[0.]*7)
        self.events = []
    def receive(self, message): self.events.append(message)
    def tick(self, now, fresh=True):
        if fresh: self.joints_at = self.status_at = now
        with patch.object(module.time, 'monotonic', return_value=now): self.pump()

class StopTests(unittest.TestCase):
    def test_requires_stable_interval(self):
        p=Probe(); p.tick(10.1); self.assertTrue(p.stop_verifying)
        for t in (10.2,10.3,10.41): p.tick(t)
        self.assertFalse(p.stop_verifying)
        self.assertEqual(p.events[-1]['state'],'stopped')
    def test_moving_does_not_confirm(self):
        p=Probe(); p.joints.velocity[0]=.2
        p.tick(10.1); p.tick(12.)
        self.assertTrue(p.stop_verifying); self.assertEqual(p.events[-1]['type'],'error')
    def test_position_drift_despite_zero_velocity(self):
        p=Probe(); p.tick(10.1); p.joints.position[0]=.001; p.tick(10.5)
        self.assertTrue(p.stop_verifying)
    def test_stale_feedback_never_confirms(self):
        p=Probe(); p.tick(10.1); p.tick(12.,False)
        self.assertTrue(p.stop_verifying)
    def test_missing_velocity_never_confirms(self):
        p=Probe(); p.joints.velocity=[]; p.tick(10.1); p.tick(12.)
        self.assertTrue(p.stop_verifying)
    def test_active_driver_never_confirms(self):
        p=Probe(); p.servo_driver_active=True; p.tick(10.1); p.tick(12.)
        self.assertTrue(p.stop_verifying)
    def test_reject_start_before_confirmation(self):
        with self.assertRaises(ValueError): Probe().start_continuous({})
    def test_noise_with_stable_positions_confirms_after_full_second(self):
        p=Probe()
        for i in range(12):
            p.joints.velocity[0]=.057 if i%2 else -.057
            p.joints.position[0]=.00015 if i%2 else -.00015
            p.tick(10.1+i*.1)
            if i<10: self.assertTrue(p.stop_verifying)
        self.assertFalse(p.stop_verifying)
    def test_slow_motion_with_low_reported_velocity_stays_blocked(self):
        p=Probe()
        for i in range(20):
            p.joints.position[0]=i*.0002
            p.joints.velocity[0]=.03
            p.tick(10.1+i*.1)
        self.assertTrue(p.stop_verifying)
    def test_repeated_feedback_is_not_new_evidence(self):
        p=Probe(); p.tick(10.1)
        for i in range(20): p.tick(10.1+i*.01,False)
        self.assertTrue(p.stop_verifying)

if __name__ == '__main__': unittest.main()
