import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
import gripper_control as control


class GripperGuards(unittest.TestCase):
    def fixtures(self):
        status = NS(hz=200, msg=NS(arm_status=0, ctrl_mode=1))
        joints = NS(hz=200, msg=[0.] * 7)
        flags = NS(**{f: False for f in control.FAULTS}, homing_status=False,
                   driver_enable_status=False)
        grip = NS(hz=200, msg=NS(mode='width', value=0., force=0., foc_status=flags))
        arm = NS(get_arm_status=lambda: status, get_joint_angles=lambda: joints)
        gripper = NS(get_gripper_status=lambda: grip, move_gripper_m=Mock())
        return arm, gripper, status, joints, grip

    def test_fault_prevents_command(self):
        arm, gripper, status, _, _ = self.fixtures()
        status.msg.arm_status = 5
        with self.assertRaises(RuntimeError):
            control.move(arm, gripper, 20, 1)
        gripper.move_gripper_m.assert_not_called()

    def test_stale_feedback_prevents_command(self):
        arm, gripper, _, _, grip = self.fixtures()
        grip.hz = 0
        with self.assertRaises(RuntimeError):
            control.move(arm, gripper, 20, 1)
        gripper.move_gripper_m.assert_not_called()

    def test_arm_motion_prevents_command(self):
        arm, gripper, _, joints, _ = self.fixtures()
        with patch.object(control.time, 'sleep', side_effect=lambda _: joints.msg.__setitem__(0, .1)):
            with self.assertRaises(RuntimeError):
                control.move(arm, gripper, 20, 1)
        gripper.move_gripper_m.assert_not_called()

    def test_vendor_stall_bit_is_not_treated_as_ready(self):
        arm, gripper, _, _, grip = self.fixtures()
        grip.msg.foc_status.homing_status = True
        with self.assertRaises(RuntimeError):
            control.move(arm, gripper, 20, 1)
        gripper.move_gripper_m.assert_not_called()


if __name__ == '__main__':
    unittest.main()
