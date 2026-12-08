"""Safety polling must remain independent of localization availability."""
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from agx_chassis_bridge.chassis_web import ChassisWeb
from agx_task_workflow.dog_ops_bridge import DogOpsBridge

class SafetyPollingTests(unittest.TestCase):
    def setUp(self):
        self.web=ChassisWeb()
        self.web.client=Mock()
        self.web.client.nav_state.return_value={'code':0,'data':{
            'running':False,'estop':{'available':True,'active':False},
            'nav_serial':{'active':False}}}
        self.web.client.status_current_pose.side_effect=TimeoutError('localization stalled')
        self.web.localization=Mock()

    def test_localization_timeout_does_not_block_safety_state(self):
        s=self.web.state(include_pose=False)
        self.assertTrue(s['connected'])
        self.assertFalse(s['state']['estop']['active'])
        self.web.client.status_current_pose.assert_not_called()
        self.web.localization.snapshot.assert_not_called()

    def test_active_estop_is_not_hidden_by_missing_localization(self):
        self.web.client.nav_state.return_value['data']['estop']['active']=True
        self.assertTrue(self.web.state(include_pose=False)['state']['estop']['active'])

    def test_safety_endpoint_failure_is_not_replaced_by_cached_success(self):
        self.web.state(include_pose=False)
        self.web.client.nav_state.side_effect=TimeoutError('safety unavailable')
        with self.assertRaises(TimeoutError):self.web.state(include_pose=False)

    def test_full_state_still_requires_localization_read(self):
        with self.assertRaises(TimeoutError):self.web.state()
        self.web.client.status_current_pose.assert_called_once()

    def test_bridge_safety_checks_do_not_read_pose_or_battery(self):
        b=DogOpsBridge.__new__(DogOpsBridge)
        b.node=SimpleNamespace(chassis=self.web)
        b._battery_value=None;b._battery=Mock(side_effect=AssertionError('battery poll forbidden'))
        s=b.chassis_state(include_battery=False)
        self.assertTrue(s['connected']);self.assertTrue(s['estop']['available'])
        self.web.client.status_current_pose.assert_not_called()
        b._battery.assert_not_called()
