"""Driver service tests with an SDK double; no CAN connection or mode writes."""
import unittest
import time
from types import SimpleNamespace as S
from agx_arm_ctrl.agx_arm_ctrl_single_node import AgxArmRosNode


class FakeArm:
    def __init__(self, moving=False):
        self.moving = moving
        self.modes = []

    def is_ok(self): return True
    def get_joint_angles(self): return S(hz=200,timestamp=time.time())
    def get_motor_states(self, index): return S(msg=S(velocity=.2 if self.moving else 0.))
    def get_arm_status(self): return S(hz=200, msg=S(arm_status=0,motion_status=0,ctrl_mode=1))
    def set_leader_mode(self): self.modes.append('leader')
    def set_normal_mode(self): self.modes.append('normal')
    def set_motion_mode(self,mode):self.modes.append(mode)


class DriverDouble:
    _drag_teach_callback = AgxArmRosNode._drag_teach_callback
    _control_gate_callback = AgxArmRosNode._control_gate_callback
    _check_can_control = AgxArmRosNode._check_can_control

    def __init__(self, moving=False):
        self.is_nero = True
        self.agx_arm = FakeArm(moving)
        self.arm_joint_count = 7
        self.drag_teach_active = False
        self.servo_active = False
        self.control_enabled = True
        self.drag_teach_pub = S(publish=lambda msg: None)


class TeachTests(unittest.TestCase):
    def test_enter_closes_gate_and_selects_leader(self):
        d = DriverDouble()
        r = d._drag_teach_callback(S(data=True),S())
        self.assertTrue(r.success)
        self.assertFalse(d.control_enabled)
        self.assertEqual(d.agx_arm.modes,['leader'])
        self.assertFalse(d._check_can_control())
        r = d._control_gate_callback(S(data=True),S())
        self.assertFalse(r.success)

    def test_exit_keeps_gate_closed(self):
        d = DriverDouble()
        d.drag_teach_active = True
        r = d._drag_teach_callback(S(data=False),S())
        self.assertTrue(r.success)
        self.assertFalse(d.control_enabled)
        self.assertFalse(d.drag_teach_active)
        self.assertEqual(d.agx_arm.modes,['normal','j'])

    def test_moving_arm_is_rejected_before_mode_write(self):
        d = DriverDouble(moving=True)
        r = d._drag_teach_callback(S(data=True),S())
        self.assertFalse(r.success)
        self.assertEqual(d.agx_arm.modes,[])


if __name__ == '__main__':
    unittest.main()
