import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from sdk_check import inspect_sdk, publish_checked
from sdk_catalog import PREVIEW, COMMANDS


class SDKContractTests(unittest.TestCase):
    def test_supported_actions_map_to_pybind_arguments(self):
        controller=Mock()
        commands=SimpleNamespace(__members__={name:object() for name in COMMANDS})
        for key in [*PREVIEW,'START']:
            index=9 if key=='PLAYTEACH' else 0
            receipt=publish_checked(controller,commands,key,index)
            controller.publish_cmd.assert_called_once_with(0.,0.,0.,commands.__members__[key],index)
            self.assertFalse(receipt['completion_verified'])
            controller.reset_mock()

    def test_no_unverified_fallback(self):
        controller=Mock()
        commands=SimpleNamespace(__members__={'DEFAULT':0})
        for key in ('STOP','RESET','ESTOP','WALK','PLAYTEACH','DANCE','PAUSE','RESUME'):
            with self.assertRaises(ValueError):
                publish_checked(controller,commands,key)
        controller.publish_cmd.assert_not_called()

    def test_readiness_check_never_initializes_or_publishes(self):
        ctrl=Mock()
        sdk=SimpleNamespace(HighController=ctrl,ControlCmd=SimpleNamespace(__members__=dict.fromkeys(COMMANDS)))
        self.assertTrue(inspect_sdk(sdk)['sdk_api_compatible'])
        ctrl.publish_cmd=None
        self.assertFalse(inspect_sdk(sdk)['sdk_api_compatible'])
        ctrl.instance.assert_not_called()
        ctrl.init.assert_not_called()
