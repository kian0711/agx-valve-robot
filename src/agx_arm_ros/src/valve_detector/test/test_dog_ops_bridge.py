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
        self.arm = SimpleNamespace(snapshot=Mock(return_value={
            'telemetry': {'fresh': True, 'error': 0, 'busy': None}, 'execution_ready': True,
            'saved_pose': {'phase': 'idle', 'active': False},
        }), at_initial_position=Mock(return_value=True), submit=Mock())
        self.node = SimpleNamespace(chassis=self.chassis, arm=self.arm,
            workflow=SimpleNamespace(navigation_guard=Mock()), _start=Mock(return_value=(True, 'ok')),
            _status=Mock(return_value={'camera': True}))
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
        self.assertEqual(thread.call_args.kwargs['args'], (True,))

    def test_unready_recovery_keeps_boot_recovery(self):
        self.arm.snapshot.return_value['execution_ready'] = False
        with patch('valve_detector.dog_ops_bridge.threading.Thread') as thread:
            self.bridge.recover_arm()
        self.assertEqual(thread.call_args.kwargs['args'], (False,))

    def test_return_uses_web_ros_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch('valve_detector.dog_ops_bridge.Path.is_file', return_value=True), \
                 patch('valve_detector.dog_ops_bridge.subprocess.Popen') as process, \
                 patch.dict('valve_detector.dog_ops_bridge.os.environ', {'ROS_DOMAIN_ID':'0'}):
                self.bridge._launch_return(Path(tmp)/'return.log')
            self.assertEqual(process.call_args.kwargs['env']['ROS_DOMAIN_ID'], '0')
            self.assertNotIn('ROS_DOMAIN_ID=6', process.call_args.args[0][2])

    def test_planned_recovery_does_not_stop_driver_services(self):
        self.bridge._recover_arm_planned = Mock()
        with patch('valve_detector.dog_ops_bridge.subprocess.run') as run:
            self.bridge._recover_arm(planned=True)
        self.bridge._recover_arm_planned.assert_called_once()
        run.assert_not_called()

    def test_unready_recovery_aligns_then_plans_full_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            process = Mock(returncode=0)
            process.poll.return_value = 0
            ready = {'telemetry':{'fresh':True,'moveit':True,'arm_jog_ready':True},
                     'joint_ready':True,'fault_code':0}
            self.bridge.arm_status = Mock(return_value=ready)
            self.bridge.ensure_arm_ready = Mock()
            self.bridge._recover_arm_planned = Mock()
            fake_bridge = SimpleNamespace(JOINT_LIMITS={f'joint{i}':(-1.74,2.14) for i in range(1,8)})
            import valve_detector
            with patch('valve_detector.dog_ops_bridge.Path', return_value=Path(tmp)/'recovery.log'), \
                 patch('valve_detector.dog_ops_bridge.subprocess.run'), \
                 patch('valve_detector.dog_ops_bridge.subprocess.Popen',return_value=process) as popen, \
                 patch.dict(sys.modules,{'valve_detector.arm_bridge':fake_bridge}), \
                 patch.object(valve_detector,'arm_bridge',fake_bridge,create=True):
                self.bridge._recover_arm(planned=False)
            self.assertIn('--prepare-planning',popen.call_args.args[0])
            self.assertNotIn('--home',popen.call_args.args[0])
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
