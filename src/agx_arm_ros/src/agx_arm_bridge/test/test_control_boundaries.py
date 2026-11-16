"""Control contracts use synthetic state and never construct hardware nodes."""
import ast
import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from agx_arm_bridge import arm_bridge, arm_commands
from agx_arm_bridge.arm_application import ArmApplication
from agx_arm_bridge.arm_model import ArmModel
from agx_arm_bridge.planning_lifecycle import PlanningLifecycle


def test_legacy_imports_resolve_to_the_same_application_and_diagnostics():
    from agx_studio_web.web_arm import WebArm
    from agx_studio_web import snapshot_diagnostics as old
    from agx_arm_bridge import snapshot_diagnostics as new
    assert WebArm is ArmApplication
    assert old is new


def test_two_arm_event_sinks_cannot_overwrite_each_other():
    first, second = Mock(), Mock()
    a = arm_bridge.Bridge.__new__(arm_bridge.Bridge)
    b = arm_bridge.Bridge.__new__(arm_bridge.Bridge)
    a._event_sink, b._event_sink = first, second
    original = arm_bridge.emit
    a.emit({'type': 'telemetry', 'source': 'first'})
    b.emit({'type': 'stopped', 'source': 'second'})
    a.emit({'type': 'telemetry', 'source': 'first-again'})
    assert [x.args[0]['source'] for x in first.call_args_list] == ['first', 'first-again']
    second.assert_called_once_with({'type': 'stopped', 'source': 'second'})
    assert arm_bridge.emit is original


def test_command_line_bridge_retains_json_stdout(capsys):
    arm = arm_bridge.Bridge.__new__(arm_bridge.Bridge)
    arm._event_sink = None
    arm.emit({'type': 'stopped', 'message': 'fixture'})
    assert json.loads(capsys.readouterr().out) == {'type': 'stopped', 'message': 'fixture'}


def admission(monkeypatch):
    import queue
    checked = []
    monkeypatch.setattr('agx_studio_common.speed_limits.validate_web_command', checked.append)
    gate = Mock()
    monkeypatch.setattr(arm_commands, 'require_boot_home', gate)
    arm = NS(effector_type='none', saved_pose_active=False, xyz_active=False,
             busy=False, hold_active=False, workflow_owner=None, recovery_active=False,
             stop_verifying=False, inbox=queue.Queue(maxsize=100),
             assert_limits_ready=Mock(), cancel_sequence=Mock())
    return arm, checked, gate


def test_release_protocol_and_boot_gate_are_enforced_before_enqueue(monkeypatch):
    arm, checked, gate = admission(monkeypatch)
    request = {'cmd': 'jog_start', 'client': 'operator', 'seq': 1}
    with pytest.raises(ValueError, match='刷新网页'):
        arm_commands.submit_command(arm, request)
    assert arm.inbox.empty() and checked == [request]
    gate.assert_called_once()
    arm_commands.submit_command(arm, dict(request, release_protocol=3))
    assert arm.inbox.get_nowait() == dict(request, release_protocol=3)
    arm.assert_limits_ready.assert_called_once()


@pytest.mark.parametrize('key,limit', [('speed_mm_s',30.),('speed_deg_s',20.)])
@pytest.mark.parametrize('case', ['maximum','over','nan','inf','bool'])
def test_remote_arm_speed_ceiling_before_enqueue(monkeypatch, key, limit, case):
    arm, _, gate = admission(monkeypatch)
    request = dict(cmd='jog_start', client='operator', seq=1, release_protocol=3,
                   joystick_space='xyz', joystick_axes=[1., 0., 0.], joystick_frame=1,
                   speed_mm_s=30., speed_deg_s=20.)
    request[key]={'maximum':limit,'over':limit+.001,'nan':float('nan'),'inf':float('inf'),'bool':True}[case]
    if case == 'maximum':
        arm_commands.submit_command(arm, request)
        assert arm.inbox.get_nowait() == request
        gate.assert_called_once()
        arm.assert_limits_ready.assert_called_once()
    else:
        with pytest.raises(ValueError):
            arm_commands.submit_command(arm, request)
        assert arm.inbox.empty()
        gate.assert_not_called()
        arm.assert_limits_ready.assert_not_called()


@pytest.mark.parametrize('command', ['stop', 'disable', 'jog_stop'])
def test_stop_paths_remain_available_while_stop_confirmation_is_pending(monkeypatch, command):
    arm, _, gate = admission(monkeypatch)
    arm.stop_verifying = True
    request = {'cmd': command, 'client': 'operator', 'seq': 7}
    arm_commands.submit_command(arm, request)
    assert arm.inbox.get_nowait() == request
    gate.assert_not_called()


def test_motion_is_rejected_while_stop_confirmation_is_pending(monkeypatch):
    arm, _, _ = admission(monkeypatch)
    arm.stop_verifying = True
    with pytest.raises(ValueError, match='停止尚未确认'):
        arm_commands.submit_command(arm, {'cmd': 'jog_start', 'release_protocol': 3})
    assert arm.inbox.empty()


def test_foreign_task_heartbeat_does_not_extend_xyz_lease(monkeypatch):
    arm, _, _ = admission(monkeypatch)
    arm.xyz_client, arm.xyz_seq, arm.xyz_heartbeat_at = 'owner', 1, 10.
    arm_commands.submit_command(arm, {'cmd': 'xyz_heartbeat', 'client': 'other', 'seq': 1})
    assert arm.xyz_heartbeat_at == 10. and arm.inbox.empty()


def test_workflow_ownership_still_rejects_other_operators(monkeypatch):
    arm, _, _ = admission(monkeypatch)
    arm.workflow_owner = 'task'
    with pytest.raises(ValueError, match='占用机械臂'):
        arm_commands.submit_command(arm, {'cmd': 'enable', 'client': 'other'})
    assert arm.inbox.empty()


def test_display_geometry_uses_explicit_angles_without_mutating_them():
    model = ArmModel.__new__(ArmModel)
    model.model = [
        dict(name='joint1', type='revolute', parent='base', child='arm',
             xyz=[1., 0., 0.], rpy=[0., 0., 0.], axis=[0., 0., 1.], mimic=None),
        dict(name='tool', type='fixed', parent='arm', child='tip',
             xyz=[2., 0., 0.], rpy=[0., 0., 0.], axis=[0., 0., 1.], mimic=None),
    ]
    angles = {'joint1': math.pi / 2}
    before = copy.deepcopy(angles)
    segments = model.geometry(angles)
    assert angles == before
    assert len(segments) == 2
    np.testing.assert_allclose(segments[-1]['b'], [1., 2., 0.], atol=1e-12)
    np.testing.assert_allclose(np.array(model.link_transforms['tip'])[:3, 3], [1., 2., 0.], atol=1e-12)


def planning():
    arm = NS(recovery_active=False, stop_verifying=False, hold_active=False,
             busy=False, arm_action_active=False, gripper_action_active=False,
             servo_driver_active=False, ready_for_reseed=lambda: True,
             cartesian_service=Mock(), gate_service=Mock(), receive=Mock())
    launch = Mock()
    lifecycle = PlanningLifecycle(arm, launch=launch, managed=lambda: True,
                                  publisher_factory=Mock())
    return arm, lifecycle, launch


def callback(arm):
    return arm.gate_service.call_async.return_value.add_done_callback.call_args.args[0]


def test_planning_request_only_closes_output_and_waits_for_ack():
    arm, lifecycle, launch = planning()
    lifecycle.request_planning_sync()
    request = arm.gate_service.call_async.call_args.args[0]
    assert request.data is False
    assert lifecycle.commands.empty()
    launch.assert_not_called()
    callback(arm)(NS(result=lambda: NS(success=True)))
    assert lifecycle.commands.get_nowait()['cmd'] == 'sync_planning'
    launch.assert_not_called()


@pytest.mark.parametrize('reason', ['motion', 'cancel', 'rejected'])
def test_late_or_failed_planning_ack_cannot_enqueue_recovery(reason):
    arm, lifecycle, launch = planning()
    guard = Mock()
    lifecycle.request_planning_sync(return_guard=guard)
    if reason == 'motion':
        arm.busy = 'executing'
    elif reason == 'cancel':
        guard.side_effect = ValueError('fixture cancellation')
    callback(arm)(NS(result=lambda: NS(success=reason != 'rejected')))
    assert lifecycle.commands.empty() and arm.planning_sync_pending is False
    launch.assert_not_called()


def test_unmanaged_planning_cannot_touch_gate_or_service():
    arm, lifecycle, launch = planning()
    lifecycle._managed = lambda: False
    with pytest.raises(ValueError):
        lifecycle.request_planning_sync()
    arm.gate_service.call_async.assert_not_called()
    launch.assert_not_called()


def test_control_domain_has_no_web_or_task_host_dependencies():
    package = Path(__file__).resolve().parents[1] / 'agx_arm_bridge'
    for name in ('arm_application.py', 'arm_commands.py', 'arm_state.py',
                 'arm_model.py', 'planning_lifecycle.py', 'snapshot_diagnostics.py'):
        tree = ast.parse((package / name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith(('agx_studio_web', 'agx_task_workflow')), name
            if isinstance(node, ast.Import):
                assert all(not entry.name.startswith(('agx_studio_web', 'agx_task_workflow'))
                           for entry in node.names), name
