import math
import unittest

from valve_detector.handle_motor_pair import (
    HANDLE_MOTOR_PROFILE, handle_pose_status, paired_motor_command,
)


TARGET = {f'joint{i}': math.radians(value) for i, value in enumerate(
    (3.675, 25.447, 1.118, 91.529, -0.028, -1.541, -35.517), 1,
)}


def snapshot(joints=None):
    return {'telemetry': {'fresh': True, 'error': 0, 'busy': None,
                          'holding': False, 'controller_active': False,
                          'joints': dict(TARGET if joints is None else joints)},
            'execution_ready': True, 'teach_active': False, 'teach_pending': False,
            'saved_pose': {'phase': 'done', 'pose_id': 'handle_horizontal'}}


class HandleMotorPairTests(unittest.TestCase):
    def test_exact_preset_and_manual_command_only(self):
        raw = {'cmd': 'run_operation', 'paired_pose': 'handle_horizontal',
               'site_safe': True, 'client': 'test', 'rpm': 74.6}
        result = paired_motor_command(raw, snapshot(), TARGET)
        self.assertEqual(result['rpm'], 10.0)
        self.assertEqual(result['turns'], 0.501)
        self.assertEqual(result['kd'], 2.001)
        self.assertEqual(result['finish_mode'], 'turns')
        self.assertNotIn('paired_pose', result)
        self.assertEqual(HANDLE_MOTOR_PROFILE['torque_stop_nm'], 20.001)

    def test_stale_done_flag_does_not_authorize_motor(self):
        moved = dict(TARGET, joint4=TARGET['joint4'] + math.radians(2))
        self.assertFalse(handle_pose_status(snapshot(moved), TARGET)['ready'])
        with self.assertRaisesRegex(ValueError, '尚未到'):
            paired_motor_command({'cmd': 'run_operation', 'paired_pose': 'handle_horizontal',
                                  'site_safe': True, 'client': 'test'}, snapshot(moved), TARGET)

    def test_no_arm_motion_or_unsafe_site(self):
        active = snapshot()
        active['telemetry']['busy'] = 'executing'
        self.assertFalse(handle_pose_status(active, TARGET)['ready'])
        with self.assertRaisesRegex(ValueError, '现场安全'):
            paired_motor_command({'cmd': 'run_operation', 'paired_pose': 'handle_horizontal',
                                  'site_safe': False, 'client': 'test'}, snapshot(), TARGET)


if __name__ == '__main__':
    unittest.main()
