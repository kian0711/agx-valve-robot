import ast
import json
import logging
from pathlib import Path
import runpy
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

ROOT = Path(__file__).parent

class IndependentStartupTests(unittest.TestCase):
    def test_startup_never_imports_robot_or_navigation(self):
        tree=ast.parse((ROOT/'boot_alignment.py').read_text(encoding='utf-8-sig'))
        imports=[n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]
        self.assertEqual(imports,['pathlib'])
        module=runpy.run_path(str(ROOT/'boot_alignment.py'))
        with tempfile.TemporaryDirectory() as directory:
            config=Path(directory)/'config.json'
            module['main'].__globals__['CONFIG']=config
            for enabled in (False,True):
                config.write_text(json.dumps({'enabled':enabled}))
                module['main']()

    def make_home(self, connected=True, available=True, active=False, moving=False):
        tree=ast.parse((ROOT/'boot_home.py').read_text(encoding='utf-8-sig'))
        klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='BootHome')
        env=dict(threading=threading,time=time,math=__import__('math'),
                 boot_status=lambda:{'phase':'waiting','ready':False},
                 auto_home_paused_for_can=lambda:False,
                 _exception_logger=logging.getLogger('test'),_safety_logger=logging.getLogger('test'))
        exec(compile(ast.Module(body=[klass],type_ignores=[]),'boot_home.py','exec'),env)
        bridge=Mock()
        bridge.recovery={'active':False,'phase':'idle'}
        bridge.node.workflow=NS(active=False,prepared=False)
        bridge.arm_status.return_value={'telemetry':{'fresh':True},'travel_ready':False}
        bridge.chassis_state.return_value={'connected':connected,'estop':{'available':available,'active':active},'nav_serial':{'active':moving}}
        web=NS(bridge=bridge,active_job=lambda:False,ops=NS(queue_status=lambda:{'state':'idle'}))
        home=env['BootHome'](web);home.save=Mock();home._start_limit_prepare=Mock(return_value=False)
        return home,bridge

    def test_offline_waits_without_login_or_motion(self):
        home,b=self.make_home(connected=False)
        home.tick();home.tick()
        b.login.assert_not_called();b.recover_arm.assert_not_called()
        self.assertFalse(home.attempted)
        self.assertEqual(home.save.call_args.args[0],'waiting')

    def test_unsafe_chassis_never_moves_arm(self):
        for options in ({'available':False},{'active':True},{'moving':True}):
            with self.subTest(options=options):
                home,b=self.make_home(**options);home.tick()
                b.login.assert_not_called();b.recover_arm.assert_not_called()

    def test_online_safe_chassis_keeps_existing_recovery(self):
        home,b=self.make_home();home.tick()
        b.recover_arm.assert_called_once();self.assertTrue(home.attempted)

    def test_arm_fault_or_stale_feedback_prevents_motion(self):
        for telemetry in ({'fresh':False},{'fresh':True,'error':1},{'fresh':True,'holding':True}):
            home,b=self.make_home();b.arm_status.return_value['telemetry']=telemetry
            home.tick();b.recover_arm.assert_not_called()

if __name__=='__main__':unittest.main()
