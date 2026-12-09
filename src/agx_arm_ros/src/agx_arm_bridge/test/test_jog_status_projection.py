from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from agx_arm_bridge import arm_state
from agx_arm_bridge.arm_bridge import JOINT_LIMITS

def fixture(monkeypatch):
    monkeypatch.setattr(arm_state.time,'monotonic',lambda:10.)
    monkeypatch.setattr(arm_state,'boot_status',lambda:dict(ready=True,phase='ready',message='ready'))
    service=NS(service_is_ready=lambda:True,server_is_ready=lambda:True)
    node=NS(tcp_at=10.,joints_at=10.,status_at=10.,tcp=None,
        status=NS(arm_status=0,ctrl_mode=1),
        joints=NS(name=list(JOINT_LIMITS),position=[0.]*7),
        stop_verifying=False,teach_active=False,teach_pending=False,
        planning_sync_pending=False,reseed_required=False,teach_recovering=False,
        _healthy=Mock(),continuous_ready=lambda:True,
        geometry=Mock(return_value=[]),leader_angles={},
        telemetry=dict(fresh=True,error=0,arm_status=0,stop_pending=False,p=[0,0,0]),
        _arm_jog_alignment=lambda:(True,''),event={},
        effector_type='agx_gripper',limit_recovery={},last_jog_stop=None,
        saved_pose_operation={},saved_pose_active=False,xyz_operation={},
        teach_result_serial=0,teach_result_ok=None,enable_result_serial=0,
        enabled_result=True,execute_action=service,teach_client=service,
        servo_status=0,servo_driver_active=False,servo_driver_message='',
        continuous_report={},driver_report={},enable_client=service,
        link_transforms={},model_source='fixture',model_error='')
    return node

@pytest.mark.parametrize('case',['ready','stale','stop','mode','limits','boot','fault','teach','session'])
def test_compact_and_full_preserve_same_admission_and_feedback(monkeypatch,case):
    node=fixture(monkeypatch)
    if case=='stale':node.tcp_at=0.
    elif case=='stop':node.stop_verifying=True;node.telemetry['stop_pending']=True
    elif case=='mode':node.status.ctrl_mode=2
    elif case=='limits':node.joints.position[0]=10.
    elif case=='boot':monkeypatch.setattr(arm_state,'boot_status',lambda:dict(ready=False,phase='failed',message='fixture'))
    elif case=='fault':node._healthy.side_effect=ValueError('driver fault');node.telemetry['error']=1
    elif case=='teach':node.teach_active=True
    elif case=='session':
        node.owner='g11-fixture';node.hold_seq=12;node.hold_active=True
        node.continuous_active=True;node.continuous_starting=False
        node.joystick_vector=('rpy',(1,0,0),8)
    full=arm_state.snapshot(node);node.geometry.reset_mock()
    compact=arm_state.snapshot(node,jog_only=True)
    node.geometry.assert_not_called()
    for key in ('event','boot_home','control_mode','control_mode_fresh','jog_ready','jog_reason'):
        assert compact[key]==full[key]
    expected_session=dict(client=None,seq=None,space=None,state='stopping' if case=='stop' else 'idle')
    if case=='session':expected_session=dict(client='g11-fixture',seq=12,space='rpy',state='active')
    assert compact['jog_session']==expected_session
    assert compact['telemetry']=={k:full['telemetry'].get(k) for k in ('fresh','error','arm_status','stop_pending')}
    assert 'transforms' not in compact and 'segments' not in compact
    assert 'snapshot_diagnostics' in compact

def test_display_geometry_failure_cannot_break_control_status(monkeypatch):
    node=fixture(monkeypatch);node.geometry.side_effect=RuntimeError('display only')
    assert arm_state.snapshot(node,jog_only=True)['jog_ready']
    with pytest.raises(RuntimeError):arm_state.snapshot(node)
