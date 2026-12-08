"""Guarded planning reseed tests: no hardware nodes or production ROS traffic."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import math
import pytest
from sensor_msgs.msg import JointState
from agx_arm_bridge import planning_lifecycle as module
from agx_arm_bridge.arm_bridge import JOINT_LIMITS


@pytest.fixture
def rig(monkeypatch):
    clock = [100.]
    monkeypatch.setattr(module.time, 'monotonic', lambda: clock[0])
    real = {n: (bounds[0]+bounds[1])/2 for n, bounds in JOINT_LIMITS.items()}
    real['gripper'] = .02
    arm = NS(effector_type='agx_gripper', recovery_active=True,
             stop_verifying=False, hold_active=False, busy=False,
             arm_action_active=False, gripper_action_active=False,
             servo_driver_active=False, ready_for_reseed=lambda: True,
             _healthy=lambda: dict(real), _gripper_ready=Mock(), receive=Mock(),
             cartesian_service=Mock(), gate_service=Mock(),
             joint_plan_client=Mock(), execute_action=Mock(),
             create_client=Mock(), control_joints=None, control_joints_at=0.)
    pubs = {}
    def publisher(kind, topic, depth):
        pub = Mock()
        pub.get_subscription_count.return_value = 1
        pubs[topic] = pub
        return pub
    launch = Mock(side_effect=AssertionError('must not restart planning'))
    lifecycle = module.PlanningLifecycle(arm, launch=launch, managed=lambda: True,
                                         publisher_factory=publisher)
    guard = Mock()
    probe = Mock()
    probe.done.return_value = False
    arm.create_client.return_value.call_async.return_value = probe
    def request():
        lifecycle.request_planning_sync(return_guard=guard)
    def ack(success=True):
        callback = arm.gate_service.call_async.return_value.add_done_callback.call_args.args[0]
        callback(NS(result=lambda: NS(success=success)))
        lifecycle.process_arm_launches()
    def tick(dt=.02, feedback=True):
        clock[0] += dt
        if feedback:
            arm.control_joints = JointState(name=list(real), position=list(real.values()))
            arm.control_joints_at = clock[0]
        lifecycle.process_arm_launches()
    return NS(**locals())


def start(r):
    r.request()
    r.ack()
    r.tick()  # Publish only after ACK.


def reach_probe(r):
    start(r)
    r.tick()
    r.tick(.15)
    assert r.arm.create_client.return_value.call_async.called


def test_gripper_reseed_requires_gate_ack_and_separate_controller_topics(rig):
    r = rig
    r.request()
    assert r.arm.gate_service.call_async.call_args.args[0].data is False
    r.lifecycle.process_arm_launches()
    assert not r.pubs
    r.ack()
    r.tick()
    assert set(r.pubs) == {'/arm_controller/joint_trajectory',
                           '/gripper_controller/joint_trajectory'}
    for topic, pub in r.pubs.items():
        msg = pub.publish.call_args.args[0]
        expected = ['gripper'] if topic.startswith('/gripper') else list(JOINT_LIMITS)
        assert msg.joint_names == expected
        assert list(msg.points[0].positions) == [r.real[n] for n in expected]
        assert list(msg.points[0].velocities) == [0.]*len(expected)
    assert r.arm.planning_sync_pending
    assert r.launch.call_count == 0


def test_success_waits_for_fresh_alignment_and_actual_collision_response(rig):
    r = rig
    reach_probe(r)
    request = r.arm.create_client.return_value.call_async.call_args.args[0]
    assert request.group_name == 'arm'
    assert dict(zip(request.robot_state.joint_state.name,
                    request.robot_state.joint_state.position)) == r.real
    assert r.arm.planning_sync_pending
    r.probe.done.return_value = True
    r.probe.result.return_value = NS(valid=True)
    r.tick()
    assert r.arm.planning_sync_error is None
    assert not r.arm.planning_sync_pending
    assert r.lifecycle._last_return_sync_wall > 0
    assert r.arm.gate_service.call_async.call_count == 1  # never opens output


@pytest.mark.parametrize('value', [None, float('nan'), float('inf'), -.001, .101])
def test_bad_gripper_feedback_never_publishes(rig, value):
    r = rig
    if value is None:
        del r.real['gripper']
    else:
        r.real['gripper'] = value
    start(r)
    assert '夹爪反馈无效' in r.arm.planning_sync_error
    assert all(not pub.publish.called for pub in r.pubs.values())


@pytest.mark.parametrize('case', ['missing_subscriber', 'stale_feedback',
                                  'gripper_mismatch', 'planner_offline', 'probe_stalled'])
def test_timeout_never_restarts_or_releases_return(rig, case):
    r = rig
    start(r)
    if case == 'missing_subscriber':
        # Restart a fresh guarded request whose gripper subscriber is missing.
        r.lifecycle._fast_sync['sent'] = None
        r.pubs['/gripper_controller/joint_trajectory'].get_subscription_count.return_value = 0
    if case == 'planner_offline':
        r.arm.joint_plan_client.service_is_ready.return_value = False
    for _ in range(45):
        if case == 'gripper_mismatch':
            r.arm.control_joints = JointState(name=list(r.real),
                position=[v + (.01 if n=='gripper' else 0) for n,v in r.real.items()])
            r.arm.control_joints_at = r.clock[0]+.1
        r.tick(.1, feedback=case not in ('stale_feedback', 'gripper_mismatch'))
    assert '超时' in r.arm.planning_sync_error
    assert not hasattr(r.lifecycle, '_last_return_sync_wall')
    r.launch.assert_not_called()
    assert r.arm.gate_service.call_async.call_count == 1


@pytest.mark.parametrize('case', ['cancel', 'arm_motion', 'gripper_motion', 'nonfinite', 'busy'])
def test_changed_state_cancels_pending_probe_and_does_not_release(rig, case):
    r = rig
    reach_probe(r)
    if case == 'cancel':
        r.guard.side_effect = ValueError('cancelled')
    elif case == 'arm_motion':
        r.real['joint1'] += .003
    elif case == 'gripper_motion':
        r.real['gripper'] += .0003
    elif case == 'nonfinite':
        r.real['joint1'] = float('nan')
    else:
        r.arm.busy = 'executing'
    r.tick()
    assert r.arm.planning_sync_error
    r.probe.cancel.assert_called_once()
    assert not hasattr(r.lifecycle, '_last_return_sync_wall')


def test_collision_rejection_blocks_return(rig):
    r = rig
    reach_probe(r)
    r.probe.done.return_value = True
    r.probe.result.return_value = NS(valid=False)
    r.tick()
    assert '碰撞核验' in r.arm.planning_sync_error
    assert not hasattr(r.lifecycle, '_last_return_sync_wall')


def test_missing_gripper_subscriber_blocks_both_publications(rig):
    r = rig
    r.request()
    r.ack()
    r.pubs['/gripper_controller/joint_trajectory'].get_subscription_count.return_value = 0
    r.tick()
    assert all(not pub.publish.called for pub in r.pubs.values())


def test_no_effector_uses_only_arm_controller(rig):
    r = rig
    r.arm.effector_type = 'none'
    del r.real['gripper']
    reach_probe(r)
    assert set(r.pubs) == {'/arm_controller/joint_trajectory'}


def test_failed_gate_ack_sends_no_trajectory(rig):
    r = rig
    r.request()
    r.ack(False)
    r.tick()
    assert not r.pubs
    assert r.arm.planning_sync_error


def test_loss_of_alignment_discards_even_a_successful_probe(rig):
    r = rig
    reach_probe(r)
    r.probe.done.return_value = True
    r.probe.result.return_value = NS(valid=True)
    r.arm.control_joints.position[0] += .01
    r.tick(feedback=False)
    assert r.arm.planning_sync_pending
    assert r.lifecycle._fast_sync['probe'] is None
    assert not hasattr(r.lifecycle, '_last_return_sync_wall')


def test_stale_gripper_status_aborts_without_releasing_return(rig):
    r = rig
    reach_probe(r)
    r.arm._gripper_ready.side_effect = ValueError("stale gripper")
    r.tick()
    assert r.arm.planning_sync_error == "stale gripper"
    r.probe.cancel.assert_called_once()
    assert not hasattr(r.lifecycle, "_last_return_sync_wall")
