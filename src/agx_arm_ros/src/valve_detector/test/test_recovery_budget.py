"""Offline recovery deadline/entry tests; no nodes, services or motors started."""
import queue
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import pytest
from sensor_msgs.msg import JointState
from geometry_msgs.msg import PoseStamped
from moveit_msgs.msg import RobotTrajectory
from trajectory_msgs.msg import JointTrajectoryPoint

from agx_arm_bridge.arm_bridge import JOINT_LIMITS
from agx_arm_bridge.limit_recovery import LIMIT_CHECK_COMMANDS, retreat_target, RECOVERY_TIMEOUT_S
from agx_arm_bridge.saved_pose import SavedPoseControl
from agx_studio_web.web_arm import WebArm


def fixture():
    c = SavedPoseControl(); c.init_saved_pose()
    for name in ('xyz_active','busy','hold_active','arm_action_active','gripper_action_active',
                 'gripper_busy','workflow_owner','teach_active','teach_pending','reseed_required'):
        setattr(c, name, False)
    actual = dict.fromkeys(JOINT_LIMITS, 0.)
    actual['joint2'] = JOINT_LIMITS['joint2'][0] - .001
    c._healthy = Mock(return_value=actual)
    c.workflow_sample = Mock(return_value={'execution_ready': True})
    c.sequence_cancelled = Mock(return_value=False)
    c.joint_plan_client = Mock(); c.joint_plan_client.service_is_ready.return_value = True
    c.gate_service = Mock(); c.gate_service.service_is_ready.return_value = True
    c._arm_jog_alignment = Mock(return_value=(True, ''))
    c.joints = JointState(name=list(actual), position=list(actual.values()))
    c.operation_generation = 0; c.tcp = PoseStamped()
    c.visual_plan = Mock(); c._check_execution_start = Mock(); c.execute_plan = Mock()
    c.owner = None
    def stop(message):
        c.operation_generation += 1
        c.saved_pose_receive({'type': 'stopped', 'message': message})
    c._stop = Mock(side_effect=stop)
    return c, actual, retreat_target(actual, JOINT_LIMITS)


def begin(c, target):
    with patch('agx_arm_bridge.saved_pose.time.monotonic', return_value=10.):
        c.start_saved_pose({'client':'automatic-limit-retreat','seq':1,'speed_deg_s':1.}, recovery_target=target)


def result(actual, target):
    tr = RobotTrajectory()
    tr.joint_trajectory.joint_names = list(actual)
    for values, sec in ((actual, 0), (target, 2)):
        point = JointTrajectoryPoint(positions=list(values.values()), velocities=[0.]*7, accelerations=[0.]*7)
        point.time_from_start.sec = sec
        tr.joint_trajectory.points.append(point)
    return Mock(result=Mock(return_value=NS(motion_plan_response=NS(error_code=NS(val=1), trajectory=tr))))


def test_recovery_budget_starts_with_planning_and_cannot_be_extended():
    c, actual, target = fixture(); begin(c, target)
    assert RECOVERY_TIMEOUT_S == 5. and c.saved_pose_deadline == 15.
    with patch('agx_arm_bridge.saved_pose.time.monotonic', return_value=11.), \
         patch('agx_arm_bridge.saved_pose.validate_path', return_value=(actual,2.,1.)), \
         patch('agx_arm_bridge.saved_pose.model_speed_limits', return_value={}):
        c.saved_pose_planned(result(actual,target),c.operation_generation,1,actual)
        c.execute_plan.assert_not_called()
        callback = c.gate_service.call_async.return_value.add_done_callback.call_args.args[0]
        callback(NS(result=lambda: NS(success=True)))
    assert c.saved_pose_deadline == 15.
    c.execute_plan.assert_called_once_with({'seq':1})


@pytest.mark.parametrize('phase', ['planning','executing','verifying'])
def test_all_recovery_phases_stop_at_five_seconds(phase):
    c, actual, target = fixture(); begin(c,target); c.busy=phase
    with patch('agx_arm_bridge.saved_pose.time.monotonic', return_value=15.):
        c.tick_saved_pose()
    assert '5 秒' in c._stop.call_args.args[0]
    assert c.saved_pose_operation['phase']=='failed' and not c.saved_pose_active
    c.execute_plan.assert_not_called()


def test_late_planning_result_never_starts_or_publishes():
    c,actual,target=fixture();begin(c,target); f=result(actual,target)
    with patch('agx_arm_bridge.saved_pose.time.monotonic', return_value=15.):
        c.saved_pose_planned(f,c.operation_generation,1,actual)
    f.result.assert_not_called();c.execute_plan.assert_not_called();c.visual_plan.publish.assert_not_called()
    c._stop.assert_called_once()


def test_path_that_cannot_fit_stable_feedback_window_is_rejected():
    c,actual,target=fixture();begin(c,target)
    with patch('agx_arm_bridge.saved_pose.time.monotonic', return_value=13.), \
         patch('agx_arm_bridge.saved_pose.validate_path', return_value=(actual,2.,1.)), \
         patch('agx_arm_bridge.saved_pose.model_speed_limits', return_value={}):
        c.saved_pose_planned(result(actual,target),c.operation_generation,1,actual)
    assert '不提高恢复速度' in c._stop.call_args.args[0]
    c.execute_plan.assert_not_called();c.visual_plan.publish.assert_not_called()


def test_old_callback_after_timeout_cannot_restart():
    c,actual,target=fixture();begin(c,target); generation=c.operation_generation
    with patch('agx_arm_bridge.saved_pose.time.monotonic', return_value=15.):c.tick_saved_pose()
    c.saved_pose_planned(result(actual,target),generation,1,actual)
    c.execute_plan.assert_not_called()


@pytest.mark.parametrize('command', sorted(LIMIT_CHECK_COMMANDS))
def test_all_web_arm_motion_entries_reject_limit_before_queue(command):
    c=NS(effector_type='agx_gripper',saved_pose_active=False,xyz_active=False,xyz_client=None,
         teach_active=False,teach_pending=False,workflow_owner=None,busy=None,hold_active=False,
         assert_limits_ready=Mock(side_effect=ValueError('limit recovery required')),inbox=Mock())
    with patch('agx_arm_bridge.arm_commands.require_boot_home'), \
         patch('agx_studio_common.speed_limits.validate_web_command'):
        with pytest.raises(ValueError,match='limit recovery required'):
            WebArm.submit(c,{'cmd':command,'client':'operator','seq':1,'release_protocol':3})
    c.inbox.put_nowait.assert_not_called()


@pytest.mark.parametrize('command', ['stop','jog_stop','disable'])
def test_stop_and_disable_never_call_limit_guard(command):
    c=NS(effector_type='none',saved_pose_active=False,xyz_active=False,workflow_owner=None,
         assert_limits_ready=Mock(side_effect=AssertionError('blocked stop')),inbox=Mock(),cancel_sequence=Mock())
    with patch('agx_studio_common.speed_limits.validate_web_command'),patch('agx_studio_common.stop_trace.trace_stop'):
        WebArm.submit(c,{'cmd':command,'client':'operator','seq':1})
    c.assert_limits_ready.assert_not_called();c.inbox.put_nowait.assert_called_once()


@pytest.mark.parametrize('command',sorted(LIMIT_CHECK_COMMANDS))
def test_queued_motion_is_checked_again_and_not_replayed(command):
    c=NS(inbox=queue.Queue(),tick_limit_recovery=Mock(),tick_saved_pose=Mock(),pump=Mock(),
         xyz_active=False,workflow_stop_reason=None,workflow_owner=None,saved_pose_active=False,
         assert_limits_ready=Mock(side_effect=ValueError('limit changed')),receive=Mock())
    c.inbox.put({'cmd':command,'client':'operator','seq':1})
    WebArm.process(c)
    assert c.inbox.empty()
    assert c.receive.call_args.args[0]['message']=='limit changed'
    c.assert_limits_ready.reset_mock();WebArm.process(c);c.assert_limits_ready.assert_not_called()


@pytest.mark.parametrize('entry',['recover_arm','ensure_arm_ready'])
def test_task_recovery_cannot_bypass_limits_or_start_services(entry):
    import threading
    from agx_task_workflow.dog_ops_bridge import DogOpsBridge
    bridge=DogOpsBridge.__new__(DogOpsBridge)
    bridge.node=NS(arm=NS(assert_limits_ready=Mock(side_effect=ValueError('limit recovery required'))),motion_units=Mock())
    bridge._prepare_lock=threading.Lock()
    with patch('agx_arm_bridge.saved_pose.select_pose',return_value=('initial','initial',{})):
        with pytest.raises(ValueError,match='limit recovery required'):getattr(bridge,entry)()
    assert not bridge.node.motion_units.mock_calls


def test_valve_preparation_checks_limits_before_owning_arm():
    from agx_task_workflow.valve_workflow import ValveWorkflow
    workflow=ValveWorkflow.__new__(ValveWorkflow)
    workflow.node=NS(arm=NS(assert_limits_ready=Mock(side_effect=ValueError('limit recovery required')),_healthy=Mock()))
    with pytest.raises(ValueError,match='limit recovery required'):workflow._pose()
    workflow.node.arm._healthy.assert_not_called()
