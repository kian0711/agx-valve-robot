"""Planning acknowledgments and feedback convergence, using synthetic peers."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from agx_arm_bridge.planning_lifecycle import PlanningLifecycle
from agx_arm_bridge.saved_pose import SavedPoseControl


def fixture():
    arm = NS(recovery_active=True, stop_verifying=False, hold_active=False, busy=False,
             arm_action_active=False, gripper_action_active=False, servo_driver_active=False,
             ready_for_reseed=lambda: True, cartesian_service=Mock(), gate_service=Mock(),
             receive=Mock(), control_joints=None, control_joints_at=0.,
             _healthy=Mock(return_value={'joint1': 1.}))
    lifecycle = PlanningLifecycle(arm, launch=Mock(), managed=lambda: True, publisher_factory=Mock())
    return arm, lifecycle


def test_recovery_guard_and_late_cancellation():
    arm, lifecycle = fixture()
    with pytest.raises(ValueError, match='尚未停稳'):
        lifecycle.request_planning_sync()
    guard = Mock()
    lifecycle.request_planning_sync(return_guard=guard)
    done = arm.gate_service.call_async.return_value.add_done_callback.call_args.args[0]
    done(NS(result=lambda: NS(success=True)))
    assert lifecycle.commands.get_nowait()['return_guard'] is guard
    assert guard.call_count == 2
    lifecycle._sync_pending = False
    guard = Mock()
    lifecycle.request_planning_sync(return_guard=guard)
    guard.side_effect = ValueError('cancelled')
    done = arm.gate_service.call_async.return_value.add_done_callback.call_args.args[0]
    done(NS(result=lambda: NS(success=True)))
    assert lifecycle.commands.empty() and not arm.planning_sync_pending


def test_fast_sync_needs_fresh_converged_feedback_and_cancels_on_drift(monkeypatch):
    arm, lifecycle = fixture()
    now = [10.]
    monkeypatch.setattr('agx_arm_bridge.planning_lifecycle.time.monotonic', lambda: now[0])
    lifecycle._sync_pub = Mock()
    lifecycle._sync_pub.get_subscription_count.return_value = 1
    lifecycle._sync_pending = True
    state = {'guard': Mock(), 'target': {'joint1': 1.}, 'started': 10., 'sent': None, 'stable': None}
    lifecycle._fast_sync = state
    lifecycle._tick_fast_sync()
    assert lifecycle._sync_pub.publish.call_count == 1 and state['sent'] == 10.
    arm.control_joints = NS(name=['joint1'], position=[1.])
    arm.control_joints_at = now[0] = 10.1
    lifecycle._tick_fast_sync()
    assert lifecycle._sync_pending
    arm.control_joints_at = now[0] = 10.21
    lifecycle._tick_fast_sync()
    assert not lifecycle._sync_pending and not arm.planning_sync_error
    lifecycle._fast_sync = dict(state, started=10.21, sent=None, stable=None)
    arm._healthy.return_value = {'joint1': 1.01}
    lifecycle._tick_fast_sync()
    assert arm.planning_sync_error and lifecycle._sync_pub.publish.call_count == 1
    lifecycle._fast_sync = dict(state, guard=Mock(side_effect=ValueError('cancelled')), sent=None)
    lifecycle._tick_fast_sync()
    assert arm.planning_sync_error == 'cancelled' and lifecycle._sync_pub.publish.call_count == 1


def test_cancelled_gate_ack_never_executes_but_current_ack_does():
    arm = NS(operation_generation=3, saved_pose_active=True, busy='enabling',
             gate_service=Mock(), _stop=Mock(), saved_pose_operation={},
             assert_recovery_deadline=Mock(), _check_execution_start=Mock(), execute_plan=Mock())
    ack = NS(result=lambda: NS(success=True))
    SavedPoseControl._saved_pose_gate_ready(arm, ack, 2, 10)
    arm.execute_plan.assert_not_called()
    assert arm.gate_service.call_async.call_args.args[0].data is False
    arm.operation_generation = 2
    arm.busy = 'enabling'
    SavedPoseControl._saved_pose_gate_ready(arm, ack, 2, 10)
    arm.assert_recovery_deadline.assert_called_once()
    arm.execute_plan.assert_called_once_with({'seq': 10})


def test_expired_recovery_budget_rejects_even_a_successful_gate_ack():
    arm = NS(operation_generation=2, saved_pose_active=True, busy='enabling',
             gate_service=Mock(), _stop=Mock(), saved_pose_operation={},
             assert_recovery_deadline=Mock(side_effect=ValueError('deadline expired')),
             _check_execution_start=Mock(), execute_plan=Mock())
    SavedPoseControl._saved_pose_gate_ready(arm, NS(result=lambda: NS(success=True)), 2, 10)
    arm.execute_plan.assert_not_called()
    arm._check_execution_start.assert_not_called()
    assert arm.gate_service.call_async.call_args.args[0].data is False
    assert arm.saved_pose_operation['phase'] == 'failed'
