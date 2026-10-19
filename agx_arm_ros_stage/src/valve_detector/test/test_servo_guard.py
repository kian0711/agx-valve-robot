"""Continuous-driver guards, with no real SDK connection or motion."""
import math
import time
import unittest
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from types import SimpleNamespace as S
from agx_arm_ctrl.servo_guard import validate_servo_setpoint
from agx_arm_ctrl.agx_arm_ctrl_single_node import AgxArmRosNode


class DriverDouble:
    _halt_servo = AgxArmRosNode._halt_servo
    _servo_watchdog = AgxArmRosNode._servo_watchdog
    _servo_trajectory = AgxArmRosNode._servo_trajectory

    def __init__(self):
        self.servo_active = True
        self.servo_started_at = self.servo_lease_at = self.servo_packet_at = time.monotonic()
        self.sent = []
        self.servo_diagnostics = {}
        self.drag_teach_active = False
        self.arm_joint_names = [f'joint{i}' for i in range(1,8)]
        self.arm_limits = dict.fromkeys(self.arm_joint_names,(-1.,1.))
        self.agx_arm = S(get_joint_angles=lambda:S(hz=200,msg=[.1]*7),
                         get_arm_status=lambda:S(hz=200,msg=S(arm_status=0,ctrl_mode=1)),
                         is_ok=lambda:True,move_j=lambda q:self.sent.append(q))

    def get_logger(self): return S(info=lambda reason:None)
    def get_clock(self): return S(now=lambda:S(nanoseconds=1_000_000_000_000))


class ServoGuardTests(unittest.TestCase):
    def frame(self):
        msg=JointTrajectory()
        msg.joint_names=[f'joint{i}' for i in range(1,8)]
        point=JointTrajectoryPoint()
        point.positions=[.101]*7
        point.velocities=[.01]*7
        point.time_from_start.nanosec=20_000_000
        msg.points=[point]
        return msg

    def test_servo_zero_timestamp_means_execute_now(self):
        n=DriverDouble()
        n._servo_trajectory(self.frame())
        self.assertTrue(n.servo_active)
        self.assertEqual(n.sent,[[.101]*7])

    def test_stale_nonzero_timestamp_still_stops(self):
        n=DriverDouble()
        msg=self.frame()
        msg.header.stamp.sec=1
        n._servo_trajectory(msg)
        self.assertFalse(n.servo_active)
        self.assertEqual(n.sent,[[.1]*7])

    def test_zero_stamp_cannot_admit_a_long_trajectory(self):
        n=DriverDouble()
        msg=self.frame()
        msg.points[0].time_from_start.sec=2
        n._servo_trajectory(msg)
        self.assertFalse(n.servo_active)
        self.assertEqual(n.sent,[[.1]*7])

    def test_valid_small_setpoint(self):
        limits = {f'joint{i}':(-1.,1.) for i in range(1,8)}
        self.assertEqual(validate_servo_setpoint(list(limits),[.001]*7,[.01]*7,dict.fromkeys(limits,0.),limits),[.001]*7)

    def test_bad_frames_are_rejected(self):
        limits = {f'joint{i}':(-1.,1.) for i in range(1,8)}
        for positions,velocities in [([.1]*7,[0.]*7),([math.nan]*7,[0.]*7),([0.]*7,[1.]*7)]:
            with self.assertRaises(ValueError):
                validate_servo_setpoint(list(limits),positions,velocities,dict.fromkeys(limits,0.),limits)

    def test_lease_loss_holds_actual_position(self):
        n=DriverDouble()
        n.servo_lease_at -= 1
        n._servo_watchdog()
        self.assertFalse(n.servo_active)
        self.assertEqual(n.sent,[[.1]*7])

    def test_closed_gate_ignores_all_output(self):
        n=DriverDouble()
        n.servo_active=False
        n._servo_trajectory(S())
        self.assertEqual(n.sent,[])


if __name__=='__main__':unittest.main()
