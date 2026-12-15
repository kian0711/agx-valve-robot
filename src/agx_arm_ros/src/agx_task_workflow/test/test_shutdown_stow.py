"""Test manual pre-poweroff stowing with fake feedback only."""
import threading
import unittest
from unittest.mock import Mock, patch

from agx_task_workflow import dog_ops_bridge as ops


class StowTest(unittest.TestCase):
    def setUp(self):
        b = self.b = ops.DogOpsBridge.__new__(ops.DogOpsBridge)
        b.node = Mock()
        b.node.arm.assert_limits_ready = Mock()
        b._recovery_lock = threading.Lock()
        b._recovery_cancelled = {}
        b._recovery_cancel = threading.Event()
        b._retract_process = None
        b.recovery = dict(active=False, pose_id='stow')
        self.target = b._recovery_target = {f'joint{i}': 0. for i in range(1, 8)}
        self.t = dict(fresh=True, arm_status=0, joints=self.target.copy(), velocity=[0.] * 7,
                      gripper=dict(fresh=True))
        self.status = dict(execution_ready=True, travel_ready=True, telemetry=self.t)
        b.arm_status = Mock(return_value=self.status)
        b.chassis_state = Mock(return_value=dict(connected=True, estop=dict(available=True, active=False)))
        self.now = 0.
        for p in (patch.object(ops, 'boot_status', return_value={'ready': True}),
                  patch.object(ops, 'time'), patch.object(ops, '_paths')):
            p.start()
            self.addCleanup(p.stop)
        ops.time.monotonic.side_effect = lambda: self.now
        ops.time.time.return_value = 0.
        b._recovery_cancel.wait = self.wait

    def wait(self, seconds):
        self.now += seconds
        return self.b._recovery_cancel.is_set()

    def request(self, speed=60.):
        with patch('agx_arm_bridge.saved_pose.select_pose', return_value=('stow', '收纳', self.target)), \
                patch.object(ops, 'threading') as threads:
            result = self.b.recover_arm(speed, 'stow', 'operator', 1, return_only=True)
            threads.Thread.return_value.start.assert_called_once()
            return result

    def test_speed_is_capped_and_boot_is_required(self):
        ops.boot_status.return_value = {'ready': False}
        with self.assertRaises(ValueError):
            self.request()
        ops.boot_status.return_value = {'ready': True}
        self.assertEqual(self.request(30.)['speed_deg_s'], 4.)

    def test_keep_lower_speed_and_reject_load(self):
        self.t['gripper']['grasp_holding'] = True
        with self.assertRaises(ValueError):
            self.request()
        self.t['gripper']['grasp_holding'] = False
        self.assertEqual(self.request(2.)['speed_deg_s'], 2.)

    def test_already_stowed_still_requires_dwell(self):
        self.b._launch_return = Mock()
        self.b._recover_arm_planned()
        self.b._launch_return.assert_not_called()
        self.assertGreaterEqual(self.now, .8)
        self.assertTrue(self.b.recovery_status()['stow_verified'])
        self.t['velocity'][6] = .1
        self.assertFalse(self.b.recovery_status()['stow_verified'])

    def test_completed_path_waits_for_live_feedback(self):
        self.t['joints']['joint7'] = 1.
        def finish(*args):
            self.b._retract_process = Mock(returncode=0)
            self.b._retract_process.poll.return_value = 0
            self.t['joints']['joint7'] = 0.
        self.b._launch_return = finish
        self.b._recover_arm_planned()
        self.assertTrue(self.b.recovery_status()['stow_verified'])
        self.assertGreaterEqual(self.now, .8)

    def test_joint_state_includes_gripper_on_nero(self):
        self.t['joints']['gripper'] = .00003
        self.assertFalse(self.b._stow_still(self.status, self.target))
        self.t['velocity'].append(0.)
        self.assertTrue(self.b._stow_still(self.status, self.target))
        self.t['velocity'][6] = .2
        self.assertFalse(self.b._stow_still(self.status, self.target))

    def test_missing_or_bad_feedback_cannot_pass(self):
        for change in (dict(fresh=False), dict(joints={}), dict(velocity=[0.] * 6),
                       dict(velocity=[float('nan')] * 7), dict(error=1), dict(busy=True),
                       dict(stop_pending=True), dict(arm_status=1), dict(gripper={})):
            status = dict(self.status, telemetry=dict(self.t, **change))
            self.assertFalse(self.b._stow_still(status, self.target), change)
        self.t['velocity'][0] = .02
        with self.assertRaisesRegex(ValueError, '未确认'):
            self.b._finish_stow(self.target)

    def test_estop_or_cancel_never_confirms(self):
        self.b.chassis_state.return_value['estop']['active'] = True
        with self.assertRaisesRegex(ValueError, '急停'):
            self.b._finish_stow(self.target)
        self.b.chassis_state.return_value['estop']['active'] = False
        self.b._recovery_cancel.set()
        with self.assertRaisesRegex(ValueError, '取消'):
            self.b._finish_stow(self.target)
