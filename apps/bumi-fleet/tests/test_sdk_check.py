import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from sdk_check import inspect_sdk, HighCommandStream, map_command
from sdk_catalog import PREVIEW, COMMANDS


class SDKContractTests(unittest.TestCase):
    def test_supported_actions_map_to_pybind_arguments(self):
        controller=Mock()
        commands=SimpleNamespace(__members__={name:object() for name in COMMANDS})
        for key in [*PREVIEW,'SWITCH','STARTTEACH','SAVETEACH','WALK']:
            index=9 if key in ('PLAYTEACH','SAVETEACH') else 0
            receipt=HighCommandStream(controller,commands).tick(1,.01,'event',key,index)
            controller.publish_cmd.assert_called_once_with(0.,0.,0.,commands.__members__[key],index)
            self.assertFalse(receipt['completion_verified'])
            controller.reset_mock()

    def test_no_unverified_fallback(self):
        controller=Mock()
        commands=SimpleNamespace(__members__={'DEFAULT':0})
        for key in ('STOP','RESET','ESTOP','START','ENDTEACH','RUN','PLAYTEACH','DANCE','PAUSE','RESUME'):
            with self.assertRaises(ValueError):
                HighCommandStream(controller,commands).tick(1,.01,'evt',key)
        controller.publish_cmd.assert_not_called()

    def test_readiness_check_never_initializes_or_publishes(self):
        ctrl=Mock()
        sdk=SimpleNamespace(HighController=ctrl,ControlCmd=SimpleNamespace(__members__=dict.fromkeys(COMMANDS)))
        self.assertTrue(inspect_sdk(sdk)['sdk_api_compatible'])
        ctrl.publish_cmd=None
        self.assertFalse(inspect_sdk(sdk)['sdk_api_compatible'])
        ctrl.instance.assert_not_called()
        ctrl.init.assert_not_called()

    def test_edge_trigger_toggle_and_rate_limit(self):
        ctrl=Mock()
        clock=Mock(return_value=0.)
        stream=HighCommandStream(ctrl,SimpleNamespace(__members__={k:k for k in COMMANDS}),clock)
        stream.tick(30,0,'enable','ENABLE')
        with self.assertRaises(ValueError):
            stream.tick(0,0)
        clock.return_value=.01
        with self.assertRaises(ValueError):
            stream.tick(30,0,'second','ENABLE')
        with self.assertRaises(ValueError):
            stream.tick(0,0,'third','ENABLE')
        stream.tick(1,0,'play','PLAYTEACH',7)
        clock.return_value=.02
        with self.assertRaises(ValueError):
            stream.tick(23,0,'play','PLAYTEACH',7)
        stream.tick(23,0)
        self.assertEqual([c.args[3] for c in ctrl.publish_cmd.call_args_list],['START','PLAYTEACH','DEFAULT'])

    def test_protection_uncertain_delivery_and_invalid_axes(self):
        ctrl=Mock()
        stream=HighCommandStream(ctrl,SimpleNamespace(__members__={k:k for k in COMMANDS}))
        for mode,age in [(999,0),(26,0),(30,0),(2,1),(2,float('nan'))]:
            with self.assertRaises(ValueError):
                stream.tick(mode,age,'one','CHEER')
        ctrl.publish_cmd.assert_not_called()
        for axes in [(2,0,0),(0,True,0),(0,0,float('nan'))]:
            with self.assertRaises(ValueError):
                map_command('WALK',axes=axes)
        ctrl.publish_cmd.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            stream.tick(1,.01,'one','CHEER')
        with self.assertRaises(ValueError):
            stream.tick(1,.01,'one','CHEER')
        ctrl.publish_cmd.assert_called_once()

    def test_documented_names_and_modes(self):
        from sdk_catalog import MODES, LABELS, MOTOR_ERRORS
        self.assertEqual(set(LABELS),set(COMMANDS))
        self.assertEqual([PREVIEW[k] for k in ['SWING','SHAKE','TEAR']],['挥手','握手','擦眼泪'])
        self.assertEqual(MODES[26],'保护模式')
        self.assertEqual(MODES[30],'未使能')
        self.assertEqual(MOTOR_ERRORS[0x0C],'绕组过温')
