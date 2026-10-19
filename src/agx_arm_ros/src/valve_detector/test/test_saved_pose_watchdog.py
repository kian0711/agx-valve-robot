import unittest
from unittest.mock import Mock,patch
from valve_detector.saved_pose import SavedPoseControl


class WatchdogTests(unittest.TestCase):
    def make(self):
        c=SavedPoseControl();c.init_saved_pose();c.saved_pose_active=True
        c.saved_pose_deadline=20;c.saved_pose_heartbeat_at=0;c._stop=Mock()
        return c

    def test_lost_heartbeat_is_not_execution_timeout(self):
        c=self.make()
        with patch('valve_detector.saved_pose.time.monotonic',return_value=2):c.tick_saved_pose()
        self.assertEqual(c.saved_pose_operation['stop_reason'],'heartbeat_lost')
        self.assertIn('心跳',c._stop.call_args.args[0])

    def test_actual_deadline_is_reported_separately(self):
        c=self.make();c.saved_pose_heartbeat_at=21
        with patch('valve_detector.saved_pose.time.monotonic',return_value=21):c.tick_saved_pose()
        self.assertEqual(c.saved_pose_operation['stop_reason'],'execution_timeout')


if __name__=='__main__':unittest.main()
