"""Replay captured timing; explicitly synthetic feedback never controls hardware."""
import ast
import json
import logging
import math
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from source_layout import source_file, function_source
from agx_arm_bridge import arm_bridge
from agx_studio_web.snapshot_diagnostics import log_snapshot_exception


def extract(module, name, scope):
    path, actual_name = function_source(module, name)
    node = next(n for n in ast.walk(ast.parse(path.read_text()))
                if isinstance(n, ast.FunctionDef) and n.name == actual_name)
    from agx_studio_web.snapshot_diagnostics import snapshot_boundary
    scope['snapshot_boundary'] = snapshot_boundary
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), scope)
    return scope[actual_name]


def snapshot_arm(effector):
    now = time.monotonic()
    fixture = json.loads(Path(__file__).with_name('snapshot-field-20261020.json').read_text())
    class NoGripper(NS):
        def __getattr__(self, name):
            if 'gripper' in name:
                raise AssertionError('snapshot accessed an uninstalled gripper: ' + name)
            raise AttributeError(name)
    arm = NoGripper(effector_type=effector, tcp_at=now, joints_at=now, status_at=now,
                   tcp=NS(header=NS(stamp=NS(sec=12, nanosec=34))),
                   joints=NS(name=list(arm_bridge.JOINT_LIMITS),
                             position=[math.radians(x) for x in fixture['prehome_actual_deg']],
                             velocity=[0.0]*7),
                   status=NS(arm_status=0, err_status=0, communication_status_joint=[False]*7,
                             ctrl_mode=1), telemetry={}, event={}, limit_recovery={},
                   last_jog_stop={}, saved_pose_operation={}, saved_pose_active=False,
                   xyz_operation={}, teach_result_serial=0, teach_result_ok=True,
                   enable_result_serial=0, enabled_result=True, servo_status=0,
                   servo_driver_active=False, servo_driver_message='', continuous_report={},
                   driver_report={}, link_transforms={}, model_source='fixture', model_error='')
    for key in ['stop_verifying','teach_active','teach_pending','reseed_required',
                'teach_recovering','planning_sync_pending']:
        setattr(arm, key, False)
    arm.geometry=lambda: []
    arm.continuous_ready=lambda: True
    arm._arm_jog_alignment=lambda: (True, '')
    arm.execute_action=NS(server_is_ready=lambda: True)
    arm.teach_client=arm.enable_client=NS(service_is_ready=lambda: True)
    healthy=extract('arm_bridge', '_healthy', {'time':time,'math':math,'JOINT_LIMITS':arm_bridge.JOINT_LIMITS})
    arm._healthy=lambda: healthy(arm)
    logger=Mock()
    snap=extract('web_arm','snapshot',{'time':time,'math':math,'arm_bridge':arm_bridge,
                                     '_safety_logger':logger,'boot_status':lambda:{'ready':True}})
    return arm, lambda:snap(arm), logger


@pytest.mark.parametrize('effector',['none','agx_gripper'])
def test_post_home_snapshot_and_moving_readiness(effector):
    arm, snap, logger=snapshot_arm(effector)
    assert snap()['jog_ready'] is True


    arm.joints.velocity[0]=.11  # Synthetic hypothesis, not a recorded field velocity.
    for _ in range(106):
        state=snap()
        assert not state['jog_ready'] and not state['joint_ready']
        assert '正在运动' in state['jog_reason']
    assert sum(c.args[0].startswith('SNAPSHOT_DIAGNOSTIC ') for c in logger.error.call_args_list)==3
    assert sum(c.args[0].startswith('SNAPSHOT_EVENT ') for c in logger.error.call_args_list)==106  # first, 50, 100
    trace=next(c.args[0] for c in logger.error.call_args_list if c.args[0].startswith('SNAPSHOT_DIAGNOSTIC '))
    assert 'Traceback (most recent call last)' in trace
    assert 'ValueError: 机械臂正在运动' in trace
    assert 'feedback/joint_states' in trace and 'received_monotonic_s' in trace
    assert 'header_stamp' in trace and effector in trace
    assert '"category": "readiness_rejection"' in trace
    arm.joints.velocity=[0.]*7
    assert snap()['jog_ready'] is True


@pytest.mark.parametrize('phase',['starting','active','stopping','idle'])
def test_owned_jog_session_is_separate_from_new_motion_readiness(phase):
    arm,snap,_=snapshot_arm('none')
    arm.owner,arm.hold_seq='fixture',9
    arm.joystick_vector=('xyz',(1.,0.,0.),42)
    arm.hold_active=phase in ('starting','active')
    arm.continuous_starting=phase=='starting'
    arm.continuous_active=phase=='active'
    arm.stop_verifying=phase=='stopping'
    arm.joints.velocity[0]=.11
    state=snap()
    assert state['jog_ready'] is False
    assert state['jog_session']==dict(client='fixture',seq=9,space='xyz',state=phase)

@pytest.mark.parametrize('effector',['none','agx_gripper'])
@pytest.mark.parametrize('field',['tcp','joints','status'])
def test_missing_feedback_stays_blocked_and_diagnosed(effector,field):
    arm,snap,logger=snapshot_arm(effector)
    setattr(arm,field,None);setattr(arm,field+'_at',0.)
    assert not snap()['jog_ready']
    d=arm._snapshot_last_diagnostic
    topic={'tcp':'feedback/tcp_pose','joints':'feedback/joint_states','status':'feedback/arm_status'}[field]
    assert d[topic]['is_none'] and d[topic]['received_monotonic_s']==0.
    assert '反馈超时' in logger.error.call_args.args[0]


@pytest.mark.parametrize('field',['stop_verifying','planning_sync_pending','teach_pending'])
def test_state_gates_are_not_relaxed(field):
    arm,snap,logger=snapshot_arm('none');setattr(arm,field,True)
    assert not snap()['jog_ready']
    assert arm._snapshot_last_diagnostic[field] is True


def test_unexpected_exception_has_error_traceback():
    arm,snap,logger=snapshot_arm('none')
    def broken():
        raise TypeError('offline unexpected failure')
    arm._healthy=broken
    assert not snap()['jog_ready']
    assert 'TypeError: offline unexpected failure' in logger.error.call_args.args[0]


def test_diagnostics_failure_cannot_grant_readiness():
    arm,snap,logger=snapshot_arm('none');arm.stop_verifying=True
    logger.warning.side_effect=RuntimeError('logging unavailable')
    logger.error.side_effect=RuntimeError('logging unavailable')
    assert not snap()['jog_ready']


def test_captured_errors_all_overlap_motion_windows():
    d=json.loads(Path(__file__).with_name('snapshot-field-20261020.json').read_text())
    assert len(d['exception_times_epoch_s'])==106
    assert [sum(a<=t<=b for t in d['exception_times_epoch_s'])
            for a,b in d['execution_windows_epoch_s']]==[4,50,52]
    assert all(any(a<=t<=b for a,b in d['execution_windows_epoch_s'])
               for t in d['exception_times_epoch_s'])
