"""Offline tests: timing, release drift and maintenance fail-closed behavior."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'deploy'),
               str(ROOT/'src/agx_arm_ros/src/agx_studio_common')]
from agx_studio_common.frame_budget import FrameBudget
from arm_driver_maintenance import DriverMaintenanceHold
import runtime_audit


class FrameBudgetTests(unittest.TestCase):
    def test_independent_streams_and_no_catchup_burst(self):
        budget = FrameBudget(10)
        self.assertTrue(budget.admit('color', 0))
        self.assertFalse(budget.admit('color', .01))
        self.assertTrue(budget.admit('valve', .01))
        self.assertTrue(budget.admit('color', .1))
        self.assertTrue(budget.admit('color', 5))
        self.assertFalse(budget.admit('color', 5.001))
        self.assertTrue(budget.admit('color', 0))
        self.assertFalse(budget.admit('color', float('nan')))

    def test_30hz_source_is_bounded_per_stream(self):
        budget = FrameBudget(10)
        count = sum(budget.admit('color', i/30) for i in range(300))
        self.assertEqual(count, 100)
        self.assertEqual(budget.snapshot()['dropped'], 200)

    def test_invalid_configuration(self):
        for hz in (0, -1, float('nan'), float('inf'), 61):
            with self.assertRaises(ValueError):
                FrameBudget(hz)


class RuntimeAuditTests(unittest.TestCase):
    def test_copied_and_egg_link_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); site = root/'install/demo/lib/python3.10/site-packages'
            site.mkdir(parents=True)
            direct = site/'demo'; direct.mkdir()
            self.assertEqual(runtime_audit.installed_package(root, 'demo'), direct)
            direct.rmdir()
            source = root/'build/demo'; (source/'demo').mkdir(parents=True)
            (site/'demo.egg-link').write_text(str(source)+'\n.')
            self.assertEqual(runtime_audit.installed_package(root, 'demo'), source/'demo')
            (site/'duplicate.egg-link').write_text(str(source)+'\n.')
            with self.assertRaises(ValueError):
                runtime_audit.installed_package(root, 'demo')

    def test_detect_add_delete_and_modify(self):
        a = {'a': {'source':'1'}, 'b': {'source':'2'}}
        b = {'b': {'source':'3'}, 'c': {'source':'4'}}
        self.assertEqual(runtime_audit.changes(a, b), ['a','b','c'])

    def test_inventory_detects_install_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root/'src/agx_arm_ros/src/demo/demo'
            dest = root/'install/demo/lib/python3.10/site-packages/demo'
            source.mkdir(parents=True); dest.mkdir(parents=True)
            (source/'a.py').write_text('a=1'); (dest/'a.py').write_text('a=2')
            with patch.object(runtime_audit, 'PACKAGES', ('demo',)), patch.object(runtime_audit, 'EXTERNAL', ()):
                records, issues = runtime_audit.inventory(root)
                self.assertEqual(len(issues), 1)
                (dest/'a.py').write_text('a=1')
                self.assertEqual(runtime_audit.inventory(root)[1], [])


class MaintenanceTests(unittest.TestCase):
    def fixture(self, directory):
        state = Path(directory)/'boot-home-state.json'
        state.write_text(json.dumps({'boot_id':'boot', 'phase':'ready'}))
        hold = DriverMaintenanceHold(directory, 'boot')
        joints = {'joint'+str(i):0. for i in range(1,8)}
        return hold, joints

    def test_stationary_reload_restores_previous_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            hold, joints = self.fixture(tmp)
            old = json.dumps({'boot_id':'older', 'note':'preserve'}).encode()
            hold.hold.write_bytes(old)
            hold.begin(joints, preserve_stale=True)
            self.assertNotEqual(hold.hold.read_bytes(), old)
            hold.finish(joints, 'boot', fresh=True, error=0, idle=True)
            self.assertEqual(hold.hold.read_bytes(), old)

    def test_failure_keeps_pause(self):
        for reason in ('moved', 'stale', 'fault', 'busy', 'reboot'):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                hold, joints = self.fixture(tmp); hold.begin(joints)
                after = dict(joints)
                if reason=='moved': after['joint1']=.002
                with self.assertRaises(ValueError):
                    hold.finish(after, 'other' if reason=='reboot' else 'boot',
                                fresh=reason!='stale', error=1 if reason=='fault' else 0,
                                idle=reason!='busy')
                self.assertTrue(hold.hold.exists())

    def test_current_hold_is_never_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            hold,joints=self.fixture(tmp)
            original=json.dumps({'boot_id':'boot','owner':'another'})
            hold.hold.write_text(original)
            with self.assertRaises(FileExistsError): hold.begin(joints,preserve_stale=True)
            self.assertEqual(hold.hold.read_text(),original)



class CallbackBudgetTests(unittest.TestCase):
    def function(self, relative, name, namespace):
        import ast
        tree=ast.parse((ROOT/relative).read_text())
        function=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
        module=ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[]))
        exec(compile(module,relative,'exec'),namespace)
        return namespace[name]

    def test_detector_drops_before_image_conversion(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        class ConversionReached(Exception): pass
        namespace={'Image':object,'time':SimpleNamespace(monotonic=lambda:.01),'CvBridgeError':ValueError}
        callback=self.function('src/agx_arm_ros/src/valve_perception/valve_perception/valve_detector_node.py','_image_callback',namespace)
        budget=FrameBudget(10);budget.admit('color',0)
        bridge=Mock();bridge.imgmsg_to_cv2.side_effect=ConversionReached
        node=SimpleNamespace(_frame_budget=budget,bridge=bridge)
        callback(node,object());bridge.imgmsg_to_cv2.assert_not_called()
        namespace['time'].monotonic=lambda:.1
        with self.assertRaises(ConversionReached):callback(node,object())

    def test_web_rejects_frame_before_conversion_or_queue(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        namespace={'time':SimpleNamespace(monotonic=lambda:.01)}
        callback=self.function('src/agx_arm_ros/src/agx_studio_web/agx_studio_web/web_camera_valve.py','_image',namespace)
        budget=FrameBudget(10);budget.admit('color',0)
        node=SimpleNamespace(_image_condition=Mock(),_images_closed=False,
                             _preview_budget=budget,_pending_images={},bridge=Mock())
        callback(node,object(),'color')
        self.assertEqual(node._pending_images,{})
        node.bridge.imgmsg_to_cv2.assert_not_called()
        node._image_condition.assert_not_called()


class ReloadPreflightTests(unittest.TestCase):
    def test_dependency_drift_blocks_restart_before_reading_controls(self):
        import reload_runtime
        with patch.object(reload_runtime,'assert_lease'), patch.object(reload_runtime.subprocess,'run') as run:
            with patch.object(reload_runtime,'inventory',return_value=({},['missing dependency'])):
                with patch.object(reload_runtime,'web_environment') as environment:
                    with self.assertRaises(ValueError):reload_runtime.reload(['web'])
                    environment.assert_not_called()
                    self.assertEqual(run.call_count,1)
                    self.assertIn('check_workspace.py',run.call_args.args[0][1])


if __name__ == '__main__':
    unittest.main()
