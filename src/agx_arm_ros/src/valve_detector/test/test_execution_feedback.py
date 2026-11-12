import unittest
from unittest.mock import Mock

from agx_chassis_bridge.execution_feedback import run_feedback
from agx_chassis_bridge.chassis_web import ChassisWeb
import test_dog_ops as fixtures
import time
from agx_task_workflow.dog_ops_web import DogOpsWeb
from agx_task_workflow.dog_ops_workflow import WorkflowError


class ReceiptTests(unittest.TestCase):
    def test_acceptance_is_not_completion(self):
        result = run_feedback(7, {'run_id': 7, 'state': 'pending'}, 1)
        self.assertEqual(result['phase'], 'accepted')
        self.assertFalse(result['physical_verified'])

    def test_old_run_cannot_complete_or_fail_new_request(self):
        for state in ('finished', 'failed', 'cancelled', 'error'):
            self.assertEqual(run_feedback(7, {'run_id': 6, 'state': state}, 1)['phase'], 'awaiting_feedback')

    def test_missing_ids_never_match(self):
        self.assertEqual(run_feedback(None, {'state': 'finished'}, 1)['phase'], 'awaiting_feedback')

    def test_boolean_id_is_not_integer_run(self):
        self.assertFalse(run_feedback(1, {'run_id': True, 'state': 'finished'}, 1)['matched'])

    def test_finished_still_requires_physical_verification(self):
        result = run_feedback(7, {'run_id': 7, 'state': 'finished'}, 2)
        self.assertEqual(result['phase'], 'software_complete')
        self.assertFalse(result['physical_verified'])

    def test_timeout_and_read_errors_do_not_invent_failure(self):
        self.assertEqual(run_feedback(7, {}, 2, True)['phase'], 'awaiting_feedback')
        self.assertEqual(run_feedback(7, {}, 21, True)['phase'], 'unconfirmed')

    def test_observer_is_read_only_and_finishes(self):
        bridge = ChassisWeb.__new__(ChassisWeb)
        client = Mock()
        client.tasks_current_run.return_value = {'code': 0, 'data': {'run_id': 7, 'state': 'finished'}}
        bridge._observe_posture(client, {'run_id': 7}, 'stand')
        bridge.posture_observer.join(2)
        self.assertFalse(bridge.posture_observer.is_alive())
        self.assertEqual(bridge.posture_feedback['phase'], 'software_complete')
        self.assertEqual([c[0] for c in client.mock_calls], ['tasks_current_run'])


class WorkflowCorrelationTests(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp
    tearDown = fixtures.WorkflowTests.tearDown
    _get_to_navigation = fixtures.WorkflowTests._get_to_navigation

    def test_fresh_sdk_arrival_used_by_auto_confirmation(self):
        self._get_to_navigation()
        self.bridge.state['pose'] = dict(x=1, y=0, yaw=0, time=time.time())
        self.bridge.chassis_arrived = lambda target: dict(target_id=target, arrived=True, arrived_at=time.time())
        web = DogOpsWeb.__new__(DogOpsWeb)
        web.bridge, web.ops = self.bridge, self.ops
        calls = list(self.bridge.calls)
        web._check_auto_arrival(self.ops.job_get(self.job_id))
        self.assertEqual(self.bridge.calls, calls)

    def test_old_sdk_arrival_cannot_authorize_arm(self):
        self._get_to_navigation()
        self.bridge.state['pose'] = dict(x=1, y=0, yaw=0, time=time.time())
        self.bridge.chassis_arrived = lambda target: dict(target_id=target, arrived=True, arrived_at=time.time()-100)
        web = DogOpsWeb.__new__(DogOpsWeb)
        web.bridge, web.ops = self.bridge, self.ops
        with self.assertRaises(WorkflowError):
            web._check_auto_arrival(self.ops.job_get(self.job_id))

    def test_old_failure_does_not_fail_new_stand(self):
        self.ops.start_job(self.job_id, site_safe=True)
        self.bridge.run = {'run_id': 6, 'state': 'failed'}
        self.assertEqual(self.ops.poll(self.job_id)['phase'], 'standing')

    def test_missing_run_ids_do_not_complete_stand(self):
        self.ops.start_job(self.job_id, site_safe=True)
        self.ops.jobs[self.job_id]['stand_run_id'] = None
        self.bridge.run = {'run_id': None, 'state': 'finished'}
        self.assertEqual(self.ops.poll(self.job_id)['phase'], 'standing')

    def test_read_failure_has_diagnostic_and_no_resubmission(self):
        self.ops.start_job(self.job_id, site_safe=True)
        self.bridge.chassis_current_run = Mock(side_effect=TimeoutError())
        calls = list(self.bridge.calls)
        result = self.ops.poll(self.job_id)
        self.assertEqual(result['phase'], 'standing')
        self.assertEqual(result['execution_feedback']['phase'], 'awaiting_feedback')
        self.assertEqual(self.bridge.calls, calls)
