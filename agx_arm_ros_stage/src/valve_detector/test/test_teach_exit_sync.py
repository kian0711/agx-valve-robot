"""Regression tests for stale feedback at teaching-mode exit; no hardware."""
import queue
import time
import unittest
from unittest.mock import patch
from concurrent.futures import Future
from types import SimpleNamespace as S
from valve_detector.web_arm import WebArm
from valve_detector import web_camera_valve


class ExitDouble:
    ready_for_reseed = WebArm.ready_for_reseed
    _teach_result = WebArm._teach_result

    def __init__(self):
        self.teach_active = True
        self.teach_pending = True
        self.reseed_required = False
        self.reseed_after = 0.
        self.joints_at = self.tcp_at = self.status_at = time.monotonic()-1
        self.plan = self.plan_seq = None

    def _healthy(self): pass
    def at_initial_position(self): return False
    def receive(self, message): self.event = message


class ExitSyncTests(unittest.TestCase):
    def test_exit_waits_for_all_new_feedback(self):
        a = ExitDouble()
        f = Future()
        f.set_result(S(success=True,message='mode command sent'))
        a._teach_result(f,False)
        self.assertTrue(a.reseed_required)
        self.assertFalse(a.ready_for_reseed())
        a.joints_at = a.tcp_at = a.reseed_after+1
        self.assertFalse(a.ready_for_reseed())
        a.status_at = a.reseed_after+1
        self.assertTrue(a.ready_for_reseed())

    def test_old_alignment_cannot_cancel_exit_resync(self):
        calls = []
        f = Future()
        f.set_result(S(success=True))
        def close(req):
            calls.append(req.data)
            return f
        arm = S(reseed_required=True, _arm_jog_alignment=lambda:(True,''), ready_for_reseed=lambda:True,
                cartesian_service=S(service_is_ready=lambda:True),busy=None,hold_active=False,
                arm_action_active=False,gripper_action_active=False,
                gate_service=S(service_is_ready=lambda:True,call_async=close))
        node = S(arm=arm,_sync_pending=False,_last_sync=0.,_sync_since=time.monotonic()-3,_arm_commands=queue.Queue())
        with patch.object(web_camera_valve,'managed_systemd',return_value=True):
            web_camera_valve.ValveWebNode.sync_after_home(node)
        self.assertTrue(arm.reseed_required)
        self.assertEqual(calls,[False])
        self.assertEqual(node._arm_commands.get_nowait()['cmd'],'sync_planning')


if __name__ == '__main__':
    unittest.main()
