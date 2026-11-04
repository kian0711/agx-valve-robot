import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from valve_detector.saved_pose import SavedPoseControl


class WatchdogTests(unittest.TestCase):
    def make(self):
        c=SavedPoseControl();c.init_saved_pose();c.saved_pose_active=True
        c.saved_pose_deadline=20;c.saved_pose_heartbeat_at=0;c._stop=Mock()
        c.joints_at=c.status_at=c.tcp_at=2.
        c.status=NS(err_status=0,ctrl_mode=1,communication_status_joint=[False]*7)
        c.busy=None
        return c

    def test_lost_heartbeat_is_not_execution_timeout(self):
        c=self.make()
        with patch('valve_detector.saved_pose.time.monotonic',return_value=2):c.tick_saved_pose()
        c._stop.assert_not_called()
        self.assertNotEqual(c.saved_pose_operation.get('stop_reason'),'execution_timeout')

    def test_stale_feedback_still_stops_background_return(self):
        c=self.make();c.joints_at=1.
        with patch('valve_detector.saved_pose.time.monotonic',return_value=2):c.tick_saved_pose()
        self.assertIn('反馈过期',c._stop.call_args.args[0])

    def test_actual_deadline_is_reported_separately(self):
        c=self.make();c.saved_pose_heartbeat_at=21
        with patch('valve_detector.saved_pose.time.monotonic',return_value=21):c.tick_saved_pose()
        self.assertEqual(c.saved_pose_operation['stop_reason'],'execution_timeout')


if __name__=='__main__':unittest.main()
