import json
import math
import tempfile
import unittest
from pathlib import Path

from valve_detector.initial_pose import load_initial_target


class InitialPoseMarginTests(unittest.TestCase):
    def test_recorded_joint_near_limit_uses_recovery_safe_target(self):
        limits = {f'joint{i}': (-2.0, 2.0) for i in range(1, 8)}
        limits['joint4'] = (-1.01, 2.14)
        recorded = [0.0] * 7
        recorded[3] = math.radians(122.442)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'initial.json'
            path.write_text(json.dumps({'robot':'Nero','note':'初始位置',
                                        'joint_names':list(limits),'joint_rad':recorded}))
            target = load_initial_target(path, limits=limits)
        self.assertAlmostEqual(target['joint4'], 2.14-__import__('valve_detector.limit_recovery', fromlist=['RECOVERY_MARGIN']).RECOVERY_MARGIN)
        self.assertEqual(target['joint1'], 0.0)

    def test_recorded_position_outside_model_limit_is_rejected(self):
        limits = {f'joint{i}': (-2.0, 2.0) for i in range(1, 8)}
        recorded = [0.0] * 7
        recorded[3] = 2.1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'initial.json'
            path.write_text(json.dumps({'robot':'Nero','note':'初始位置',
                                        'joint_names':list(limits),'joint_rad':recorded}))
            with self.assertRaisesRegex(ValueError, '安全余量'):
                load_initial_target(path, limits=limits)


if __name__ == '__main__':
    unittest.main()
