import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import boot_health as health
from gripper_boot_check import home_ready


class BootRecoveryChecks(unittest.TestCase):
    def arm(self, *, persists=False, enabled=False):
        status = NS(hz=200, msg=NS(arm_status=5))
        flags = NS(**{f: False for f in health.DRIVER_FAULTS}, driver_enable_status=enabled)
        driver = NS(hz=50, msg=NS(foc_status=flags))
        arm = NS(get_arm_status=lambda: status,
                 get_joint_angles=Mock(return_value=NS(hz=200, msg=[0.] * 7)),
                 get_driver_states=Mock(return_value=driver),
                 clear_joint_error=Mock(side_effect=lambda _: setattr(status.msg, 'arm_status', 5 if persists else 6)))
        return arm, status, driver

    @patch.object(health.time, 'sleep')
    def test_clear_once_then_recheck(self, _):
        arm, _, _ = self.arm()
        guard = Mock()
        health.recover_boot_communication(arm, guard)
        arm.clear_joint_error.assert_called_once_with(255)
        self.assertEqual(arm.get_driver_states.call_count, 28)
        self.assertEqual(guard.call_count, 3)

    @patch.object(health.time, 'sleep')
    def test_persistent_fault_is_not_retried(self, _):
        arm, _, _ = self.arm(persists=True)
        with self.assertRaisesRegex(RuntimeError, 'persists'):
            health.recover_boot_communication(arm, Mock())
        arm.clear_joint_error.assert_called_once_with(255)

    def test_enabled_joint_prevents_clear(self):
        arm, _, _ = self.arm(enabled=True)
        with self.assertRaises(RuntimeError):
            health.recover_boot_communication(arm, Mock())
        arm.clear_joint_error.assert_not_called()

    def test_missing_driver_prevents_clear(self):
        arm, _, _ = self.arm()
        arm.get_driver_states.return_value = None
        with self.assertRaises(RuntimeError):
            health.recover_boot_communication(arm, Mock())
        arm.clear_joint_error.assert_not_called()

    @patch.object(health.time, 'sleep')
    def test_moving_joint_prevents_clear(self, _):
        arm, _, _ = self.arm()
        arm.get_joint_angles.side_effect = [NS(hz=200, msg=[0.] * 7), NS(hz=200, msg=[.1] * 7)]
        with self.assertRaisesRegex(RuntimeError, 'moving'):
            health.recover_boot_communication(arm, Mock())
        arm.clear_joint_error.assert_not_called()

    def test_other_fault_is_not_cleared(self):
        arm, status, _ = self.arm()
        status.msg.arm_status = 9
        health.recover_boot_communication(arm, Mock())
        arm.clear_joint_error.assert_not_called()

    def test_gripper_waits_for_full_home(self):
        self.assertFalse(home_ready({'boot_home': {'phase': 'homing', 'ready': False}}))
        with self.assertRaises(RuntimeError):
            home_ready({'boot_home': {'phase': 'failed'}})
        self.assertTrue(home_ready({'boot_home': {'phase': 'ready', 'ready': True},
                                    'execution_ready': True,
                                    'telemetry': {'fresh': True, 'arm_status': 0}}))


if __name__ == '__main__':
    unittest.main()
