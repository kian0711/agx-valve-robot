import copy
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_dog_ops import FakeBridge, PROFILE
from valve_detector.dog_ops_workflow import DogOps, WorkflowError, validate_profile, ACTIVE
from valve_detector.dog_ops_web import DogOpsWeb


class PostureBridge(FakeBridge):
    def chassis_command(self, command, **data):
        if command in ('stand', 'sit'):
            self.calls.append((command, data))
            self.run = {'active': True, 'run_id': 81, 'state': 'running'}
            return {'run_id': 81}
        return super().chassis_command(command, **data)


class PointPostureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bridge = PostureBridge()
        self.ops = DogOps(self.bridge, Path(self.tmp.name)/'jobs.json')
        profile = copy.deepcopy(PROFILE)
        profile['points'][0]['posture'] = 'sit'
        profile['points'][0]['posture_confirm'] = True
        p = self.ops.profile_put(profile)
        self.job = self.ops.jobs[self.ops.create_job(p['id'])['id']]
        self.job['phase'] = 'confirm_arrival'
        self.bridge.state.update(running=True, nav_serial={'active':False, 'arrived':True, 'target_id':62})

    def test_profile_roundtrip_and_legacy_default(self):
        self.assertEqual(validate_profile(PROFILE)['points'][0]['posture'], 'none')
        reloaded = DogOps(self.bridge, self.ops.path)
        self.assertEqual(next(iter(reloaded.profiles.values()))['points'][0]['posture'], 'sit')
        for bad in [True, 'lie', ['sit']]:
            p = copy.deepcopy(PROFILE); p['points'][0]['posture'] = bad
            with self.assertRaises(WorkflowError): validate_profile(p)

    def begin(self):
        self.ops.confirm(self.job['id'], True)
        self.assertEqual(self.job['phase'], 'point_stopping_navigation')
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'point_posture_running')

    def finish(self):
        self.bridge.run.update(active=False, state='finished')
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'confirm_point_posture')
        self.ops.confirm(self.job['id'], True)
        self.assertEqual(self.job['phase'], 'point_relocalizing')
        self.bridge.state.update(localization={'valid':True}, pose={'x':1.,'y':0.,'yaw':0.,'time':time.time()})
        self.ops.poll(self.job['id'])

    def test_sit_before_work_then_stand_before_next_point(self):
        self.begin()
        self.assertEqual([c[0] for c in self.bridge.calls], ['stop','stop_nav','sit'])
        self.finish()
        self.assertEqual(self.job['phase'], 'confirm_point')
        self.assertIn(('start_camera', {}), self.bridge.calls)
        self.ops.confirm(self.job['id'], True)
        self.assertEqual(self.job['phase'], 'point_stopping_navigation')
        self.ops.poll(self.job['id'])
        self.assertEqual(self.bridge.calls[-1][0], 'stand')
        self.finish()
        self.ops.confirm(self.job['id'], True)
        self.assertEqual(self.bridge.calls[-1], ('goto', {'map_id':6,'waypoint_id':63}))

    def test_unmatched_receipt_never_starts_arm_or_camera(self):
        self.begin(); self.bridge.run.update(run_id=80, state='finished')
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'point_posture_running')
        self.job['phase_started_at'] -= 21
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'failed')
        self.assertNotIn('start_camera', [c[0] for c in self.bridge.calls])

    def test_navigation_must_report_stopped(self):
        self.ops.confirm(self.job['id'], True)
        self.bridge.state['running'] = True
        self.ops.poll(self.job['id'])
        self.assertNotIn('sit', [c[0] for c in self.bridge.calls])
        self.job['phase_started_at'] -= 21
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'failed')

    def test_auto_mode_still_requires_actual_posture_confirmation(self):
        self.begin(); self.bridge.run.update(active=False, state='finished')
        self.job.update(auto_mode=True, auto_authorized=True)
        web = DogOpsWeb.__new__(DogOpsWeb); web.ops=self.ops; web.bridge=self.bridge
        web._advance_auto_job(self.job)
        self.assertEqual(self.job['phase'], 'confirm_point_posture')
        self.assertIn(self.job['phase'], ACTIVE)

    def test_arm_unstowed_blocks_posture(self):
        self.bridge.arm_status = lambda: {'travel_ready':False}
        with self.assertRaisesRegex(WorkflowError, '收纳'): self.ops.confirm(self.job['id'], True)
        self.assertNotIn('sit', [c[0] for c in self.bridge.calls])

    def test_stale_localization_cannot_start_work(self):
        self.begin(); self.bridge.run.update(active=False, state='finished')
        self.ops.poll(self.job['id']); self.ops.confirm(self.job['id'], True)
        self.bridge.state.update(localization={'valid':True}, pose={'x':1.,'y':0.,'yaw':0.,'time':time.time()-10})
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'point_relocalizing')
        self.assertNotIn('start_camera', [c[0] for c in self.bridge.calls])

    def test_final_sit_stays_sitting(self):
        self.job['profile']['points'] = self.job['profile']['points'][:1]
        self.begin(); self.finish()
        self.ops.confirm(self.job['id'], True)
        self.assertEqual(self.job['phase'], 'done')
        self.assertNotIn('stand', [c[0] for c in self.bridge.calls])

    def test_optional_confirmation_off_continues_only_after_matching_completion(self):
        self.job['profile']['points'][0]['posture_confirm'] = False
        self.begin()
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'point_posture_running')
        self.bridge.run.update(active=False, state='finished')
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'point_relocalizing')
        self.assertNotIn('start_camera', [c[0] for c in self.bridge.calls])
        self.bridge.state.update(localization={'valid':True}, pose={'x':1.,'y':0.,'yaw':0.,'time':time.time()})
        self.ops.poll(self.job['id'])
        self.assertEqual(self.job['phase'], 'confirm_point')

    def test_sit_uses_existing_posture_adapter(self):
        from agx_task_workflow.dog_ops_bridge import DogOpsBridge
        bridge=DogOpsBridge.__new__(DogOpsBridge)
        bridge.recovery={'active':False}
        bridge.node=SimpleNamespace(workflow=SimpleNamespace(navigation_guard=Mock()), chassis=SimpleNamespace(command=Mock(return_value={'ok':True,'result':{'code':0,'data':{'run_id':82}}})))
        with patch('agx_task_workflow.dog_ops_bridge.require_boot_home'):
            self.assertEqual(bridge.chassis_command('sit')['run_id'],82)
        bridge.node.chassis.command.assert_called_once_with({'cmd':'posture','posture':'sit'})
