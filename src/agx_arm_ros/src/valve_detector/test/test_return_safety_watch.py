"""Exercise the real return worker while alignment stalls its caller."""
import threading
import time
import unittest
from unittest.mock import Mock
import test_dog_ops_bridge as fixtures

class ReturnSafetyIntegrationTests(unittest.TestCase):
    def setUp(self):
        fixtures.BridgeTests.setUp(self)
        self.bridge.recovery.update(active=True,timings_ms={},message='waiting')
        self.bridge._recover_arm_planned=Mock()
        self.arm.planning_sync_pending=False
        self.arm.planning_sync_error=None
        self.arm.snapshot.return_value['last_jog_stop']={'timestamp':1.}
        self.arm.snapshot.return_value['telemetry']['arm_jog_ready']=True
        self.node._last_return_sync_wall=0.

    def test_blocked_alignment_caller_keeps_fresh_safety_guard(self):
        def align(*,return_guard):
            time.sleep(.95)
            return_guard()
        self.node.request_planning_sync=align
        self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_called_once_with(resident=True)

    def test_estop_change_during_alignment_still_blocks_motion(self):
        seen=threading.Event()
        state=self.chassis.state.return_value
        def read(**kw):
            if state['state']['estop']['active']:seen.set()
            return state
        self.chassis.state.side_effect=read
        def align(*,return_guard):
            state['state']['estop']['active']=True
            self.assertTrue(seen.wait(1))
            return_guard()
        self.node.request_planning_sync=align
        self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_not_called()
        self.assertEqual(self.bridge.recovery['phase'],'failed')

    def test_stalled_safety_reader_cannot_be_hidden_by_alignment_wait(self):
        release=threading.Event()
        state=self.chassis.state.return_value
        def stalled(**kw):release.wait(2);return state
        def align(*,return_guard):
            self.chassis.state.side_effect=stalled
            time.sleep(.95)
            return_guard()
        self.node.request_planning_sync=align
        try:self.bridge._return_after_stop()
        finally:release.set()
        self.bridge._recover_arm_planned.assert_not_called()
        self.assertIn('过期',self.bridge.recovery['message'])
