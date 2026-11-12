import tempfile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from valve_detector.dog_ops_bridge import DogOpsBridge
from valve_detector.dog_ops_web import DogOpsWeb


class BridgeTests(unittest.TestCase):
    def setUp(self):
        # Tests must not read the device's real, possibly failed boot gate.
        self.boot_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.boot_tmp.cleanup)
        gate_config = patch('valve_detector.boot_home.CONFIG',Path(self.boot_tmp.name)/'disabled.json')
        gate_config.start()
        self.addCleanup(gate_config.stop)
        pose = patch('valve_detector.saved_pose.load_initial_target',
            return_value={f'joint{i}': 0. for i in range(1, 8)})
        pose.start()
        self.addCleanup(pose.stop)
        self.client = Mock()
        self.client.tasks.return_value = {'code': 0, 'data': {'tasks': []}}
        self.client.tasks_current_run.return_value = {'code': 0, 'data': {'active': False}}
        self.client.maps_get.return_value = {'code': 0, 'data': {'id': 6, 'name': '开阀门啊'}}
        self.client.waypoints.return_value = {'code': 0, 'data': [{'id': 62, 'name': '阀门1'}]}
        self.chassis = SimpleNamespace(
            state=Mock(return_value={'connected': True, 'state': {
                'running': False, 'map_id': 6, 'estop': {'available': True, 'active': False},
                'nav_serial': {'active': False}}, 'pose': {'x': 0, 'y': 0, 'yaw': 0}}),
            maps=Mock(return_value={'maps': [{'id': 6, 'name': '开阀门啊'}]}),
            _client=Mock(return_value=self.client),
            command=Mock(return_value={'ok': True, 'result': {'code': 0, 'data': {'run_id': 3}}}),
            login=Mock(return_value={'ok': True}),
        )
        self.arm = SimpleNamespace(assert_limits_ready=Mock(),snapshot=Mock(return_value={
            'telemetry': {'fresh': True, 'error': 0, 'busy': None}, 'execution_ready': True,
            'saved_pose': {'phase': 'idle', 'active': False},
        }), at_initial_position=Mock(return_value=True), submit=Mock())
        self.node = SimpleNamespace(chassis=self.chassis, arm=self.arm,
            workflow=SimpleNamespace(navigation_guard=Mock()), _start=Mock(return_value=(True, 'ok')),
            _status=Mock(return_value={'camera': True}), motion_units=Mock())
        self.bridge = DogOpsBridge(self.node)
        self.bridge._battery = lambda: 36.

    def test_chassis_status_uses_existing_web_adapter(self):
        state = self.bridge.chassis_state()
        self.assertEqual(state['battery_percent'], 36.)
        self.assertEqual(state['pose']['x'], 0)
        self.assertFalse(state['nav_serial']['active'])

    def test_map_reads_points_without_loading_image(self):
        data = self.bridge.chassis_map(6)
        self.assertEqual(data['waypoints'][0]['id'], 62)
        self.client.maps_get.assert_called_once_with(6)
        self.client.waypoints.assert_called_once_with(6)

    def test_stand_runs_through_chassis_web(self):
        self.assertEqual(self.bridge.chassis_command('stand', task_id=5)['run_id'], 3)
        self.chassis.command.assert_called_once_with({'cmd': 'posture', 'posture': 'stand'})
        self.node.workflow.navigation_guard.assert_called_once()

    def test_travel_ready_uses_real_arm_feedback(self):
        self.assertTrue(self.bridge.arm_status()['travel_ready'])
        self.arm.at_initial_position.assert_called_once()

    def test_navigation_requires_actual_stowed_arm(self):
        self.arm.at_initial_position.return_value = False
        with self.assertRaisesRegex(ValueError, '行走姿态'):
            self.bridge.chassis_command('goto', waypoint_id=63)
        self.chassis.command.assert_not_called()

    def test_recovery_blocks_base_motion_but_allows_stop(self):
        self.bridge.recovery['active'] = True
        with self.assertRaisesRegex(ValueError, '恢复'):
            self.bridge.chassis_command('stand')
        self.bridge.chassis_command('stop_nav')
        self.chassis.command.assert_called_once_with({'cmd':'stop_nav'})

    def test_recovery_rejects_navigation_and_stale_feedback(self):
        self.chassis.state.return_value['state']['nav_serial']['active'] = True
        with self.assertRaisesRegex(ValueError, '停止底盘导航'):
            self.bridge.recover_arm()
        self.chassis.state.return_value['state']['nav_serial']['active'] = False
        self.arm.snapshot.return_value['telemetry']['fresh'] = False
        with self.assertRaisesRegex(ValueError, '反馈异常'):
            self.bridge.recover_arm()
        self.assertFalse(self.bridge.recovery['active'])

    def test_manual_recovery_reconnects_with_private_fallback(self):
        import json
        config = Path(self.boot_tmp.name)/'boot-home.json'
        config.write_text(json.dumps({'username':'fixture','password':'fixture-secret'}))
        config.chmod(0o600)
        connected = self.chassis.state.return_value
        self.chassis.state.side_effect = [{'connected':False}, connected]
        with patch('agx_studio_common.credentials.os.environ', {k:v for k,v in __import__('os').environ.items() if k != 'CREDENTIALS_DIRECTORY'}), \
             patch('agx_task_workflow.boot_home.CONFIG', config), \
             patch('agx_task_workflow.dog_ops_bridge.threading.Thread'):
            self.bridge.recover_arm()
        self.chassis.login.assert_called_once_with('fixture','fixture-secret')

    def test_manual_recovery_systemd_credentials_still_checks_estop(self):
        import json
        root = Path(self.boot_tmp.name)
        (root/'agx-chassis').write_text(json.dumps({'username':'fixture','password':'fixture-secret'}))
        (root/'agx-chassis').chmod(0o400)
        connected = self.chassis.state.return_value
        connected['state']['estop']['active'] = True
        self.chassis.state.side_effect = [{'connected':False},connected]
        with patch.dict('os.environ', {'CREDENTIALS_DIRECTORY':str(root)}), \
             self.assertRaisesRegex(ValueError, '急停已触发'):
            self.bridge.recover_arm()
        self.chassis.login.assert_called_once_with('fixture','fixture-secret')
        self.assertFalse(self.bridge.recovery['active'])

    def test_manual_recovery_rejects_insecure_credentials(self):
        config = Path(self.boot_tmp.name)/'boot-home.json'
        config.write_text('{"username":"fixture","password":"fixture-secret"}')
        config.chmod(0o644)
        self.chassis.state.return_value = {'connected':False}
        with patch('agx_studio_common.credentials.os.environ', {k:v for k,v in __import__('os').environ.items() if k != 'CREDENTIALS_DIRECTORY'}), \
             patch('agx_task_workflow.boot_home.CONFIG', config), \
             self.assertRaisesRegex(ValueError, '底盘自动连接失败'):
            self.bridge.recover_arm()
        self.chassis.login.assert_not_called()

    def test_recovery_alarm_does_not_claim_ready(self):
        self.arm.at_initial_position.return_value = False
        self.arm.snapshot.return_value['execution_ready'] = False
        status = self.bridge.recovery_status()
        self.assertFalse(status['travel_ready'])
        self.assertGreaterEqual(len(status['alarms']), 2)

    def test_enabled_recovery_uses_planned_return(self):
        self.arm.at_initial_position.return_value = False
        with patch('valve_detector.dog_ops_bridge.threading.Thread') as thread:
            self.bridge.recover_arm()
        self.assertEqual(thread.call_args.kwargs['args'], (True, False))  # planned, align_only

    def test_unready_recovery_keeps_boot_recovery(self):
        self.arm.snapshot.return_value['execution_ready'] = False
        with patch('valve_detector.dog_ops_bridge.threading.Thread') as thread:
            self.bridge.recover_arm()
        self.assertEqual(thread.call_args.kwargs['args'], (False, False))  # planned, align_only

    def test_return_uses_web_ros_domain(self):
        with patch('valve_detector.saved_pose.select_pose'):
            self.bridge._launch_return(Path('/tmp/unused-return.log'), 7.5, 'initial')
        self.node.motion_units.start_return.assert_called_once_with('initial', 7.5)
        root = Path(__file__).resolve().parents[5]
        self.assertIn('/env.sh', (root/'deploy/boot/run-oneshot.sh').read_text())
        self.assertIn('export ROS_DOMAIN_ID=0', (root/'deploy/boot/env.sh').read_text())

    def test_planned_recovery_does_not_stop_driver_services(self):
        self.bridge._recover_arm_planned = Mock()
        with patch('valve_detector.dog_ops_bridge.subprocess.run') as run:
            self.bridge._recover_arm(planned=True)
        self.bridge._recover_arm_planned.assert_called_once()
        run.assert_not_called()

    def test_recovery_already_at_target_uses_stable_feedback_without_trajectory(self):
        target = {f'joint{i}': 0.0 for i in range(1,8)}
        self.bridge._recovery_target = target
        self.bridge.recovery.update(active=True, name='初始位置')
        self.arm.snapshot.return_value['telemetry']['joints'] = target
        self.bridge._launch_return = Mock()
        with patch.object(self.bridge._recovery_cancel, 'wait', return_value=False):
            self.bridge._recover_arm_planned()
        self.bridge._launch_return.assert_not_called()
        self.assertEqual(self.bridge.recovery['phase'], 'done')
        self.assertFalse(self.bridge.recovery['active'])


    def test_unready_recovery_aligns_then_plans_full_home(self):
        process = Mock(returncode=0)
        process.poll.return_value = 0
        self.node.motion_units.start_prepare.return_value = process
        ready = {'telemetry':{'fresh':True,'moveit':True,'arm_jog_ready':True},
                 'joint_ready':True,'fault_code':0}
        self.bridge.arm_status = Mock(return_value=ready)
        self.bridge.ensure_arm_ready = Mock()
        self.bridge._recover_arm_planned = Mock()
        with patch('valve_detector.dog_ops_bridge.subprocess.run') as run:
            self.bridge._recover_arm(planned=False)
        self.node.motion_units.start_prepare.assert_called_once_with()
        run.assert_not_called()
        self.bridge.ensure_arm_ready.assert_called_once_with(_recovery=True)
        self.bridge._recover_arm_planned.assert_called_once()

    def test_recovery_api_requires_site_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            web = DogOpsWeb(self.node, Path(tmp)/'jobs.json', start_worker=False)
            with self.assertRaisesRegex(ValueError, '确认'):
                web.post('recovery/start', {})
            self.assertFalse(web.get('recovery')['active'])

    def test_web_restart_reobtains_real_enable_ack(self):
        before = {'telemetry':{'fresh':True,'moveit':True,'arm_jog_ready':True},
                  'execution_ready':False,'control_mode':1,'joint_ready':True,
                  'enable_service':True,'enable_result_serial':0,'enabled_result':None}
        after = {**before,'execution_ready':True,'enable_result_serial':1,'enabled_result':True}
        self.arm.snapshot.side_effect = [before, after]
        self.assertTrue(self.bridge.ensure_arm_ready()['execution_ready'])
        self.arm.submit.assert_called_once_with({'cmd':'enable','client':'dog_ops'})

    def test_enable_rejection_does_not_mark_ready(self):
        before = {'telemetry':{'fresh':True,'moveit':True,'arm_jog_ready':True},
                  'control_mode':1,'joint_ready':True,'enable_service':True,'enable_result_serial':0}
        after = {**before,'enable_result_serial':1,'enabled_result':False,'event':{'message':'驱动拒绝'}}
        self.arm.snapshot.side_effect = [before, after]
        with self.assertRaisesRegex(ValueError,'驱动拒绝'):
            self.bridge.ensure_arm_ready()

    def test_unhealthy_arm_is_not_enabled(self):
        self.arm.snapshot.return_value['telemetry']['fresh'] = False
        with self.assertRaisesRegex(ValueError,'反馈异常'):
            self.bridge.ensure_arm_ready()
        self.arm.submit.assert_not_called()

    def test_original_failure_survives_stop_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            web = DogOpsWeb(self.node, Path(tmp)/'jobs.json', start_worker=False)
            p = web.ops.profile_put({'name':'测试','map_id':6,'points':[{'waypoint_id':62}]})
            job = web.ops.create_job(p['id'])
            web.ops.jobs[job['id']].update(phase='confirm_arm',error='机械臂未就绪')
            self.chassis.command.side_effect = TimeoutError('停止超时')
            failed = web.ops.cancel(job['id'])
            self.assertEqual(failed['error'],'机械臂未就绪')
            self.assertTrue(failed['stop_errors'])

    def test_manual_command_guard_blocks_parallel_navigation(self):
        with tempfile.TemporaryDirectory() as tmp:
            web = DogOpsWeb(self.node, Path(tmp) / 'jobs.json')
            profile = web.ops.profile_put({'name': '巡检', 'map_id': 6, 'points': [{'waypoint_id': 62}]})
            job = web.ops.create_job(profile['id'])
            web.ops.jobs[job['id']]['phase'] = 'navigating'
            with self.assertRaisesRegex(ValueError, '任务正在运行'):
                web.manual_chassis_guard({'cmd': 'goto', 'waypoint_id': 62})

    def test_web_profile_and_queue_edit_delete_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            web = DogOpsWeb(self.node, Path(tmp) / 'jobs.json', start_worker=False)
            config = {'name': '巡检', 'map_id': 6, 'points': [{'waypoint_id': 62}]}
            profile = web.post('profiles', config)
            job = web.post('jobs', {'profile_id': profile['id']})
            changed = {**config, 'name': '更改后的巡检'}
            web.post(f"profiles/{profile['id']}/update", changed)
            self.assertEqual(web.get(f"jobs/{job['id']}")['profile']['name'], '巡检')
            web.post(f"jobs/{job['id']}/update", changed)
            self.assertEqual(web.get(f"jobs/{job['id']}")['profile']['name'], '更改后的巡检')
            self.assertTrue(web.post(f"jobs/{job['id']}/delete", {})['deleted'])
            self.assertTrue(web.post(f"profiles/{profile['id']}/delete", {})['deleted'])


if __name__ == '__main__':
    unittest.main()
