import ast
import importlib.util
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path('/home/dog/agx_arm')
sys.path.insert(0, str(ROOT/'src/agx_arm_ros/src/agx_studio_common'))
from agx_studio_common import feedback_fault, boot_gate


def module(path, name):
    spec=importlib.util.spec_from_file_location(name, ROOT/path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value


guard=module('deploy/hardware/camera_usb_guard.py','camera_usb_guard')
health=module('src/agx_arm_ros/src/agx_studio_web/agx_studio_web/runtime_health.py','usb_runtime_health')


class CameraTests(unittest.TestCase):
    def fixture(self, root):
        usb=root/'usb';net=root/'net';usb.mkdir();(net/'can0/statistics').mkdir(parents=True)
        expected={'can':'1-2.1','color':'1-2.4.2','depth':'1-2.4.4'}
        for key,name in expected.items():
            device=usb/name;device.mkdir()
            for attr,value in zip(('idVendor','idProduct'),guard.IDS[key]):
                (device/attr).write_text(value)
        interface=usb/expected['can']/'1-2.1:1.0';interface.mkdir()
        (net/'can0/device').symlink_to(interface)
        (net/'can0/flags').write_text('0x41')
        (net/'can0/statistics/rx_packets').write_text('2000')
        return usb,net,expected

    def test_verified_wiring_and_can_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            usb,net,expected=self.fixture(Path(tmp))
            self.assertEqual(guard.inspect(expected,usb,net),2000)

    def test_old_nested_port_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            usb,net,expected=self.fixture(Path(tmp))
            (usb/expected['color']).rename(usb/'1-2.2.2.2')
            with self.assertRaisesRegex(ValueError,'接线'):
                guard.inspect(expected,usb,net)

    def test_missing_duplicate_and_wrong_identity(self):
        for kind in ('missing','duplicate','wrong'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                usb,net,expected=self.fixture(Path(tmp))
                if kind=='missing': (usb/expected['depth']/'idProduct').unlink()
                elif kind=='wrong': (usb/expected['can']/'idProduct').write_text('0000')
                else:
                    d=usb/'1-5';d.mkdir();(d/'idVendor').write_text('1d50');(d/'idProduct').write_text('606f')
                with self.assertRaises(ValueError):guard.inspect(expected,usb,net)

    def test_link_down_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            usb,net,expected=self.fixture(Path(tmp));(net/'can0/flags').write_text('0x40')
            with self.assertRaisesRegex(ValueError,'未启动'):guard.inspect(expected,usb,net)

    def test_rx_stall_and_interface_reset(self):
        w=guard.RxWatch(100,0);w.check(200,1);w.check(200,3.9)
        with self.assertRaisesRegex(ValueError,'3 秒'):w.check(200,4)
        with self.assertRaisesRegex(ValueError,'重新创建'):guard.RxWatch(100,0).check(1,1)

    def test_fault_during_capture_stops_child_and_latches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);manifest=root/'manifest';manifest.write_text(json.dumps({k:k for k in guard.IDS}))
            boot=root/'boot';boot.write_text('boot')
            child=Mock();child.poll.return_value=None
            with patch.multiple(guard, MANIFEST=manifest, BOOT=boot, HEALTH=root/'health', FAULT=root/'fault', STOP=False), patch.object(sys,'argv',['guard','--','camera']), patch.object(guard.signal,'signal'), patch.object(guard,'inspect',side_effect=[1,2,3,4,ValueError('USB disconnected')]), patch.object(guard,'arm_ready',side_effect=AssertionError('must not depend on arm')), patch.object(guard.time,'sleep'), patch.object(guard.subprocess,'Popen',return_value=child) as start, patch.object(guard,'stop_child') as stop:
                self.assertEqual(guard.main(),78);start.assert_called_once();stop.assert_called_once_with(child)
                self.assertTrue((root/'fault').exists())
                self.assertEqual(json.loads((root/'health').read_text())['state'],'blocked')
                start.reset_mock()
                self.assertEqual(guard.main(),78);start.assert_not_called()

    def test_stop_escalates_only_camera_group(self):
        child=Mock(pid=123);child.poll.return_value=None
        child.wait.side_effect=[subprocess.TimeoutExpired('camera',4),0]
        with patch.object(guard.os,'killpg') as kill:
            guard.stop_child(child)
            self.assertEqual([c.args for c in kill.call_args_list],[(123,signal.SIGTERM),(123,0),(123,signal.SIGKILL)])

    def test_exited_launcher_does_not_leave_orphan_camera(self):
        child=Mock(pid=456);child.poll.return_value=0;child.wait.return_value=0
        with patch.object(guard.os,'killpg') as kill:
            guard.stop_child(child)
            self.assertIn((456,signal.SIGKILL),[c.args for c in kill.call_args_list])




    def test_slow_boot_waits_without_latching_and_eventually_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);manifest=root/'manifest';manifest.write_text(json.dumps({k:k for k in guard.IDS}))
            boot=root/'boot';boot.write_text('boot')
            child=Mock();child.poll.return_value=None
            count=[0]
            def sleep(_):
                count[0]+=1
                if count[0]>95:guard.STOP=True
            with patch.multiple(guard,MANIFEST=manifest,BOOT=boot,HEALTH=root/'health',FAULT=root/'fault',STOP=False), patch.object(sys,'argv',['guard','--','camera']), patch.object(guard.signal,'signal'), patch.object(guard,'inspect',side_effect=[1]*95+[2,3,4]), patch.object(guard,'arm_ready',side_effect=AssertionError('no HTTP')), patch.object(guard.time,'sleep',side_effect=sleep), patch.object(guard.time,'monotonic',side_effect=lambda:count[0]*2.), patch.object(guard.subprocess,'Popen',return_value=child) as start, patch.object(guard,'stop_child'):
                self.assertEqual(guard.main(),0)
                start.assert_called_once()
                self.assertFalse((root/'fault').exists())

    def test_unready_boot_can_be_stopped_without_starting_or_latching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);manifest=root/'manifest';manifest.write_text(json.dumps({k:k for k in guard.IDS}))
            boot=root/'boot';boot.write_text('boot')
            def sleep(_):guard.STOP=True
            with patch.multiple(guard,MANIFEST=manifest,BOOT=boot,HEALTH=root/'health',FAULT=root/'fault',STOP=False), patch.object(sys,'argv',['guard','--','camera']), patch.object(guard.signal,'signal'), patch.object(guard,'inspect',side_effect=ValueError('USB missing')), patch.object(guard.time,'sleep',side_effect=sleep), patch.object(guard.subprocess,'Popen') as start:
                self.assertEqual(guard.main(),0)
                start.assert_not_called()
                self.assertFalse((root/'fault').exists())

class FeedbackTests(unittest.TestCase):
    def method(self,name,namespace):
        source=ROOT/'src/agx_arm_ros/src/agx_arm_ctrl/agx_arm_ctrl/agx_arm_ctrl_single_node.py'
        tree=ast.parse(source.read_text())
        fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),str(source),'exec'),namespace)
        return namespace[name]

    def test_disconnect_closes_gates_reconnect_never_enables(self):
        sdk=Mock();sdk.is_ok.side_effect=[False,True,False,True]
        node=Mock(agx_arm=sdk,pub_rate=200,enable_flag=True,control_enabled=True,
                  control_ready=False,feedback_loss_latched=False,servo_active=True,servo_segment=object(),servo_lease_at=10,
                  cpv_cv_configured_joints=set(),_control_ready_logged=False)
        record=Mock();ns={'rclpy':SimpleNamespace(ok=Mock(side_effect=[True]*4+[False])),
                         'record_feedback_loss':record}
        self.method('_publish_thread',ns)(node)
        node._enable_arm.assert_not_called()
        self.assertFalse(node.enable_flag);self.assertFalse(node.control_enabled)
        self.assertFalse(node.servo_active);self.assertIsNone(node.servo_segment)
        self.assertTrue(node.feedback_loss_latched)
        record.assert_called_once_with(True)
        self.assertEqual(node._publish_joint_states.call_count,2)

    def test_control_gate_cannot_reopen_unacknowledged_fault(self):
        node=Mock(feedback_loss_latched=False);response=SimpleNamespace()
        self.method('_control_gate_callback',{'feedback_recovery_required':lambda:True})(node,SimpleNamespace(data=True),response)
        self.assertFalse(response.success);node.agx_arm.set_speed_percent.assert_not_called()

    def test_memory_latch_survives_missing_persistent_marker(self):
        node=Mock(feedback_loss_latched=True);response=SimpleNamespace()
        self.method('_control_gate_callback',{'feedback_recovery_required':lambda:False})(node,SimpleNamespace(data=True),response)
        self.assertFalse(response.success);node.agx_arm.set_speed_percent.assert_not_called()

    def test_explicit_successful_enable_clears_latch(self):
        for enabled in (True,False):
            with self.subTest(enabled=enabled):
                node=Mock(enable_flag=enabled);node._check_arm_ready.return_value=True
                node._enable_arm.return_value=True;record=Mock();response=SimpleNamespace()
                self.method('_enable_callback',{'record_feedback_loss':record})(node,SimpleNamespace(data=True),response)
                self.assertEqual(response.success,enabled)
                if enabled:record.assert_called_once_with(False)
                else:record.assert_not_called()

    def test_fault_persistence_and_boot_scoping(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'fault';b=Path(tmp)/'boot';b.write_text('a')
            self.assertFalse(feedback_fault.feedback_recovery_required(p,b))
            feedback_fault.record_feedback_loss(True,p,b)
            self.assertTrue(feedback_fault.feedback_recovery_required(p,b))
            b.write_text('b');self.assertFalse(feedback_fault.feedback_recovery_required(p,b))
            b.write_text('a');feedback_fault.record_feedback_loss(False,p,b)
            self.assertFalse(feedback_fault.feedback_recovery_required(p,b))
            p.write_text('broken');self.assertTrue(feedback_fault.feedback_recovery_required(p,b))

    def test_partial_or_wrongly_typed_marker_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'fault';b=Path(tmp)/'boot';b.write_text('a')
            for value in ({},[],{'boot_id':'a'}, {'boot_id':'a','latched':0}):
                p.write_text(json.dumps(value))
                self.assertTrue(feedback_fault.feedback_recovery_required(p,b))

    def test_auto_home_stays_paused_during_feedback_fault(self):
        with patch.object(boot_gate,'feedback_recovery_required',return_value=True):
            self.assertTrue(boot_gate.auto_home_paused_for_can())
            self.assertFalse(boot_gate.boot_status()['ready'])
            with self.assertRaises(ValueError):boot_gate.require_boot_home()

    def test_camera_guard_is_in_runtime_fingerprint(self):
        audit=module('tools/runtime_audit.py','usb_test_audit')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'deploy/hardware';folder.mkdir(parents=True)
            (folder/'guard.py').write_text('enabled=True')
            with patch.object(audit,'PACKAGES',()),patch.object(audit,'EXTERNAL',()):
                records,issues=audit.inventory(root)
            self.assertFalse(issues)
            self.assertIn('deploy/hardware/guard.py',records)

    def test_missing_health_is_not_reported_healthy(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(health.usb_health(Path(tmp))['state'],'unknown')
            (Path(tmp)/'usb-camera-fault.json').write_text(json.dumps({'reason':'CAN missing'}))
            self.assertEqual(health.usb_health(Path(tmp)),{'state':'blocked','reason':'CAN missing'})


if __name__=='__main__':
    unittest.main()
