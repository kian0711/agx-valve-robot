import copy
import unittest
from unittest.mock import Mock, patch
from test_dog_ops_bridge import BridgeTests

class ReturnHandoffTests(unittest.TestCase):
    def setUp(self):
        BridgeTests.setUp(self)
        self.bridge.recovery.update(active=True,timings_ms={},message='等待停稳')
        self.bridge._recover_arm_planned=Mock()

    def test_accepts_pending_stop_without_sync_enable(self):
        self.bridge.recovery['active']=False
        self.arm.snapshot.return_value['telemetry'].update(stop_pending=True,controller_active=True)
        self.arm.snapshot.return_value['execution_ready']=False
        self.bridge.ensure_arm_ready=Mock()
        with patch('agx_task_workflow.dog_ops_bridge.threading.Thread') as thread:
            result=self.bridge.recover_arm(client='ui',seq=1,return_only=True)
        self.assertTrue(result['active'])
        self.assertEqual(result['phase'],'waiting_stop')
        self.assertEqual(thread.call_args.kwargs['target'],self.bridge._return_after_stop)
        self.bridge.ensure_arm_ready.assert_not_called()

    def test_waits_for_stop_then_plans_without_service_restart(self):
        pending=copy.deepcopy(self.arm.snapshot.return_value)
        pending['telemetry'].update(stop_pending=True,controller_active=True)
        self.arm.snapshot.side_effect=[pending,self.arm.snapshot.return_value]
        with patch.object(self.bridge._recovery_cancel,'wait',return_value=False):self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_called_once()
        self.node.motion_units.start_prepare.assert_not_called()
        self.assertIn('stop_confirmed',self.bridge.recovery['timings_ms'])

    def test_cancel_during_wait_never_launches(self):
        self.arm.snapshot.return_value['telemetry']['stop_pending']=True
        with patch.object(self.bridge._recovery_cancel,'wait',return_value=True):self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_not_called()
        self.assertFalse(self.bridge.recovery['active'])
        self.assertIn('取消',self.bridge.recovery['message'])

    def test_stale_feedback_fails_closed(self):
        self.arm.snapshot.return_value['telemetry']['fresh']=False
        self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_not_called()
        self.node.motion_units.start_prepare.assert_not_called()
        self.assertEqual(self.bridge.recovery['phase'],'failed')

    def test_unready_timeout_does_not_restart_services(self):
        self.arm.snapshot.return_value['execution_ready']=False
        with patch('agx_task_workflow.dog_ops_bridge.time.monotonic',side_effect=[0,0,0,0,11]),patch.object(self.bridge._recovery_cancel,'wait',return_value=False):
            self.bridge._return_after_stop()
        self.assertIn('超时',self.bridge.recovery['message'])
        self.node.motion_units.start_prepare.assert_not_called()
        self.bridge._recover_arm_planned.assert_not_called()

    def test_estop_change_blocks_queued_return(self):
        self.chassis.state.return_value['state']['estop']['active']=True
        self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_not_called()
        self.assertFalse(self.bridge.recovery['active'])

    def test_cancel_after_enable_ack_never_launches(self):
        s=self.arm.snapshot.return_value
        s.update(execution_ready=False,control_mode=1,joint_ready=True,enable_service=True)
        s['telemetry'].update(moveit=True,arm_jog_ready=True)
        def enabled(**kw):
            self.bridge._recovery_cancel.set()
            return {'execution_ready':True}
        self.bridge.ensure_arm_ready=Mock(side_effect=enabled)
        self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_not_called()
        self.assertIn('取消',self.bridge.recovery['message'])

    def test_duplicate_request_rejected_without_second_worker(self):
        with patch('agx_task_workflow.dog_ops_bridge.threading.Thread') as thread:
            with self.assertRaisesRegex(ValueError,'正在执行'):
                self.bridge.recover_arm(client='ui',seq=1,return_only=True)
        thread.assert_not_called()

    def test_return_route_requires_confirmation_and_uses_normal_path(self):
        from types import SimpleNamespace as NS
        from valve_detector.dog_ops_web import DogOpsWeb
        web=DogOpsWeb.__new__(DogOpsWeb)
        web.active_job=Mock(return_value=False)
        web.ops=NS(queue_status=Mock(return_value={'state':'idle'}))
        web.bridge=NS(node=NS(workflow=NS(active=False,prepared=False)),recover_arm=Mock(return_value={}))
        with self.assertRaises(ValueError):web.post('recovery/return',{'client':'ui','seq':1})
        web.bridge.recover_arm.assert_not_called()
        web.post('recovery/return',{'client':'ui','seq':1,'site_safe':True})
        self.assertTrue(web.bridge.recover_arm.call_args.kwargs['return_only'])
        web.ops.queue_status.return_value={'state':'running'}
        with self.assertRaises(ValueError):web.post('recovery/return',{'client':'ui','seq':2,'site_safe':True})
        self.assertEqual(web.bridge.recover_arm.call_count,1)

    def test_misaligned_servo_pose_requests_sync_once_before_return(self):
        old=copy.deepcopy(self.arm.snapshot.return_value)
        old.update(execution_ready=False,planning_reason='MoveIt 的 joint2 与真机相差超过 0.03 rad')
        old['telemetry'].update(arm_jog_ready=False)
        ready=copy.deepcopy(self.arm.snapshot.return_value)
        ready['telemetry']['arm_jog_ready']=True
        self.node.request_planning_sync=Mock()
        self.arm.planning_sync_pending=False
        self.arm.snapshot.side_effect=[old,old,ready]
        with patch.object(self.bridge._recovery_cancel,'wait',return_value=False):
            self.bridge._return_after_stop()
        self.node.request_planning_sync.assert_called_once()
        self.bridge._recover_arm_planned.assert_called_once()
        self.node.motion_units.start_prepare.assert_not_called()
        guard=self.node.request_planning_sync.call_args.kwargs['return_guard']
        self.bridge._recovery_cancel.set()
        with self.assertRaisesRegex(ValueError,'取消'):guard()

    def test_sync_rejection_does_not_launch_return(self):
        self.arm.snapshot.return_value.update(execution_ready=False,planning_reason='alignment mismatch')
        self.node.request_planning_sync=Mock(side_effect=ValueError('对齐拒绝'))
        self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_not_called()
        self.assertIn('对齐拒绝',self.bridge.recovery['message'])

class ResidentReturnTests(unittest.TestCase):
    def test_resident_uses_existing_saved_pose_and_ignores_old_completion(self):
        from agx_task_workflow.dog_ops_bridge import ResidentReturn
        from types import SimpleNamespace
        arm=SimpleNamespace(submit=Mock(),snapshot=Mock(return_value={'saved_pose':{'phase':'done','seq':1}}))
        job=ResidentReturn(arm,'initial',10.)
        self.assertEqual(arm.submit.call_args.args[0]['cmd'],'saved_pose_move')
        self.assertIsNone(job.poll())
        arm.snapshot.return_value={'saved_pose':{'phase':'done','seq':job.seq}}
        self.assertEqual(job.poll(),0)

    def test_resident_cancel_marks_same_sequence(self):
        from agx_task_workflow.dog_ops_bridge import ResidentReturn
        from types import SimpleNamespace
        arm=SimpleNamespace(submit=Mock(),snapshot=Mock())
        job=ResidentReturn(arm,'initial',10.)
        job.terminate()
        self.assertEqual(arm.submit.call_args.args[0],{'cmd':'stop','client':'dog_ops_recovery','seq':job.seq})
        self.assertEqual(job.poll(),1)


class ResidentStatusRegressionTests(unittest.TestCase):
    def setUp(self):BridgeTests.setUp(self)

    def test_status_and_next_return_after_resident_completion(self):
        from agx_task_workflow.dog_ops_bridge import ResidentReturn
        job=ResidentReturn(self.arm,'initial',10.)
        self.bridge._retract_process=job
        self.assertIsNone(self.bridge.arm_status()['retract']['pid'])
        self.arm.snapshot.return_value['saved_pose']={'phase':'done','seq':job.seq,'active':False}
        self.assertEqual(self.bridge.arm_status()['retract']['returncode'],0)
        self.assertFalse(self.bridge.recovery_status()['active'])
        with patch('agx_task_workflow.dog_ops_bridge.threading.Thread'):
            result=self.bridge.recover_arm(client='ui-next',seq=2,return_only=True)
        self.assertTrue(result['active'])

    def test_legacy_job_without_pid_does_not_break_status(self):
        from types import SimpleNamespace
        self.bridge._retract_process=SimpleNamespace(poll=lambda:0)
        self.assertIsNone(self.bridge.arm_status()['retract']['pid'])
        self.assertFalse(self.bridge.recovery_status()['active'])

class NonblockingSyncGuardTests(unittest.TestCase):
    def setUp(self):
        BridgeTests.setUp(self)
        self.bridge.recovery.update(active=True,timings_ms={},message='等待',client='ui',seq=1)
        self.bridge._recover_arm_planned=Mock()

    def test_real_worker_guard_never_calls_network_in_executor(self):
        old=copy.deepcopy(self.arm.snapshot.return_value)
        old.update(execution_ready=False,planning_reason='misaligned')
        old['telemetry']['arm_jog_ready']=False
        ready=copy.deepcopy(self.arm.snapshot.return_value)
        ready['telemetry']['arm_jog_ready']=True
        self.arm.snapshot.side_effect=[old,ready]
        self.arm.planning_sync_pending=False
        captured=[]
        def request(*,return_guard):
            captured.append(return_guard)
            count=self.chassis.state.call_count
            for _ in range(100):return_guard()
            self.assertEqual(self.chassis.state.call_count,count)
        self.node.request_planning_sync=request
        with patch.object(self.bridge._recovery_cancel,'wait',return_value=False):
            self.bridge._return_after_stop()
        self.bridge._recover_arm_planned.assert_called_once()
        with patch('agx_task_workflow.dog_ops_bridge.time.monotonic',return_value=1e12):
            with self.assertRaisesRegex(ValueError,'过期'):captured[0]()
        self.bridge._recovery_cancel.set()
        with self.assertRaisesRegex(ValueError,'取消'):captured[0]()
