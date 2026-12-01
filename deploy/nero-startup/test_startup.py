"""Offline regression checks: startup must not enable through a communication fault."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('startup_under_test', Path(__file__).with_name('startup.py'))
startup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(startup)


class StartupChecks(unittest.TestCase):
    def test_communication_fault_never_enables_or_moves(self):
        calls = []
        status = NS(hz=50, msg=NS(arm_status=5, ctrl_mode=1))
        joints = NS(hz=200, msg=[0.] * 7)
        arm = NS(connect=lambda: calls.append('connect'),
                 disconnect=lambda: calls.append('disconnect'),
                 get_arm_status=lambda: status, get_joint_angles=lambda: joints,
                 get_leader_joint_angles=lambda: joints,
                 set_follower_mode=lambda: calls.append('follower'),
                 enable=lambda *a, **k: calls.append('enable'),
                 move_j=lambda *a: calls.append('move'))
        sdk = NS(AgxArmFactory=NS(create_arm=lambda config: arm),
                 create_agx_arm_config=lambda **kw: {'joint_limits': {f'joint{i}': (-2., 2.) for i in range(1, 8)}},
                 resolve_firmware_profile=lambda *a: 'v120')
        with patch.dict(sys.modules, pyAgxArm=sdk), patch.object(startup, 'load_target', return_value=({'firmware': 'v120'}, [0.] * 7)):
            with self.assertRaisesRegex(RuntimeError, 'arm status abnormal before enable: 5'):
                startup.run_arm()
        self.assertEqual(calls, ['connect', 'follower', 'disconnect'])

    def test_outside_startup_margin_stays_rejected(self):
        limits = {f'joint{i}': (-1., 1.) for i in range(1, 8)}
        with self.assertRaises(startup.AlignmentEnvelopeExceeded):
            startup.preparation_target([1.3] + [0.] * 6, [0.] * 7, limits, limits)

    def test_bounded_startup_correction_only_changes_outside_joint(self):
        limits = {f'joint{i}': (-1., 1.) for i in range(1, 8)}
        actual = [1.12, .2, -.3, .1, 0., .1, -.2]
        target, strategy = startup.preparation_target(actual, [.8] + [0.] * 6, limits, limits)
        self.assertEqual(strategy, 'validated startup inward-only alignment')
        self.assertLess(target[0], 1.)
        self.assertEqual(target[1:], actual[1:])

    def test_pose_file_is_inside_single_workspace(self):
        self.assertEqual(startup.TARGET_FILE, Path(__file__).resolve().parents[2] / 'runtime-private/config/initial_position.json')


if __name__ == '__main__':
    unittest.main()
