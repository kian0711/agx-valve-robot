"""Offline relative-action contracts: no node creation or robot commands."""
import math
from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R
from agx_arm_bridge.relative_shortcuts import shortcut_target, validate_x_path, ResidentShortcut
from agx_arm_bridge.arm_application import ArmApplication
from agx_arm_bridge.arm_bridge import Bridge
from agx_task_workflow.dog_ops_bridge import DogOpsBridge


def test_x_is_base_translation_preserving_tool_orientation():
    q=R.from_euler('xyz',[.8,.6,1.2]).as_quat().tolist()
    target,duration,points=shortcut_target([.2,-.1,.3],q,'relative_base_x',15)
    assert target['p']==pytest.approx([.215,-.1,.3])
    assert target['q']==pytest.approx(q)
    assert duration==3. and not points


def test_x_rotation_is_left_multiplication_not_tool_axis_or_orbit():
    initial=R.from_euler('xyz',[.8,.6,1.2])
    target,duration,points=shortcut_target([.2,-.1,.3],initial.as_quat().tolist(),'relative_base_x90')
    assert len(points)==45 and duration==9.
    assert target['p']==[.2,-.1,.3]
    for i,point in enumerate(points,1):
        expected=R.from_rotvec([math.radians(i*2),0,0])*initial
        assert (expected.inv()*R.from_quat(point['q'])).magnitude()<1e-12
        assert point['p']==[.2,-.1,.3]
    assert (initial*R.from_rotvec([math.pi/2,0,0])).inv().__mul__(R.from_quat(target['q'])).magnitude()>.1


@pytest.mark.parametrize('p,q,action',[
    ([0,0,float('nan')],[0,0,0,1],'relative_base_x'),
    ([0,0,0],[0,0,0,0],'relative_base_x90'),
    ([0,0,0],[0,0,0,1],'free_rotation')])
def test_invalid_target_rejected(p,q,action):
    with pytest.raises(ValueError):shortcut_target(p,q,action)


MODEL="""<robot name="test">
<link name="base_link"/><link name="turn"/><link name="tcp_link"/>
<joint name="angle" type="revolute"><parent link="base_link"/><child link="turn"/>
<origin xyz="0.2 0.1 0.3"/><axis xyz="1 0 0"/></joint>
<joint name="fixed" type="fixed"><parent link="turn"/><child link="tcp_link"/>
<origin rpy="0.8 0.6 1.2"/></joint></robot>"""


def path(degrees):
    return NS(joint_names=['angle'],points=[NS(positions=[math.radians(v)]) for v in degrees])


def target():
    return shortcut_target([.2,.1,.3],R.from_euler('xyz',[.8,.6,1.2]).as_quat().tolist(),'relative_base_x90')[0]


def test_rotation_geometry_validates_complete_positive_path():
    report=validate_x_path(path(range(0,91,2)),target(),MODEL)
    assert report['max_tcp_drift_mm']==0
    assert report['max_axis_error_deg']==0


@pytest.mark.parametrize('angles',[[0,20,40],[0,-30,-90],[0,40,20,90],[0,91,90]])
def test_partial_wrong_direction_and_reverse_paths_rejected(angles):
    with pytest.raises(ValueError):validate_x_path(path(angles),target(),MODEL)


def test_rotation_with_tcp_orbit_rejected():
    bad=MODEL.replace('rpy="0.8 0.6 1.2"','xyz="0 0.1 0" rpy="0.8 0.6 1.2"')
    with pytest.raises(ValueError):validate_x_path(path(range(0,91,2)),target(),bad)


def test_only_fixed_shortcut_may_exceed_normal_orientation_bound():
    q=R.from_euler('x',90,degrees=True).as_quat().tolist()
    pose=NS(position=NS(x=0.,y=0.,z=0.),orientation=NS(x=0.,y=0.,z=0.,w=1.))
    rig=NS(tcp=NS(pose=pose),hold_active=False,xyz_active=True,xyz_operation={})
    with pytest.raises(ValueError):Bridge._target_pose(rig,{'p':[0,0,0],'q':q})
    rig.xyz_operation={'shortcut':'relative_base_x90'}
    Bridge._target_pose(rig,{'p':[0,0,0],'q':q})
    with pytest.raises(ValueError):
        Bridge._target_pose(rig,{'p':[0,0,0],'q':R.from_euler('x',91,degrees=True).as_quat().tolist()})


def test_start_requires_recovery_owner_and_uses_measured_pose():
    pose=NS(position=NS(x=.3,y=.1,z=.2),orientation=NS(x=0.,y=0.,z=0.,w=1.))
    rig=NS(teach_active=False,teach_pending=False,reseed_required=False,busy=False,hold_active=False,
           arm_action_active=False,gripper_action_active=False,gripper_busy=False,recovery_active=True,
           _healthy=Mock(),sequence_cancelled=lambda *a:False,_arm_jog_alignment=lambda:(True,''),
           workflow_sample=lambda:{'execution_ready':True},tcp=NS(pose=pose),plan_target=Mock())
    data={'client':'web','seq':1,'coordinate_mode':'shortcut','shortcut':'relative_base_x','speed_mm_s':5.,'distance_mm':15.}
    with pytest.raises(ValueError):ArmApplication.start_xyz(rig,data,True)
    rig.plan_target.assert_not_called()
    data['client']='dog_ops_recovery'
    ArmApplication.start_xyz(rig,data,True)
    assert rig.plan_target.call_args.args[0]['target']['p']==pytest.approx([.315,.1,.2])
    assert rig.preview_desired_duration==3.
    assert rig.xyz_operation['client']=='dog_ops_recovery'


def test_shortcut_heartbeat_expiration_stops_only_relative_actions(monkeypatch):
    import threading
    import agx_task_workflow.dog_ops_bridge as module
    monkeypatch.setattr(module.time,'monotonic',lambda:10.)
    rig=NS(recovery={'client':'x','seq':1,'pose_id':'relative_base_x90'},
           _recovery_cancelled={},_recovery_cancel=threading.Event(),_recovery_seen=8.)
    with pytest.raises(ValueError,match='断联'):DogOpsBridge._check_recovery_session(rig)
    assert rig._recovery_cancel.is_set()
    rig._recovery_cancel.clear();rig.recovery['pose_id']='initial'
    DogOpsBridge._check_recovery_session(rig)
    assert not rig._recovery_cancel.is_set()


def test_adapter_never_retries_start_and_requires_real_arrival():
    arm=NS(submit=Mock())
    process=ResidentShortcut(arm,'relative_base_x',{'distance_mm':15.})
    arm.snapshot=lambda:{'xyz_operation':{'seq':process.seq,'phase':'executing','target':target()}}
    assert process.poll() is None
    assert [c.args[0]['cmd'] for c in arm.submit.call_args_list]==['xyz_move','xyz_heartbeat']
    snapshot={'execution_ready':True,'telemetry':{'fresh':True,'error':0,'p':target()['p'],'q':target()['q']},
              'xyz_operation':{'seq':process.seq,'phase':'done','target':target()}}
    arm.snapshot=lambda:snapshot
    assert process.poll()==0
    assert len([c for c in arm.submit.call_args_list if c.args[0]['cmd']=='xyz_move'])==1
    snapshot['telemetry']['p']=[0,0,0]
    assert not process.verified(snapshot)
    snapshot['telemetry']['p']=target()['p'];snapshot['telemetry']['fresh']=False
    assert not process.verified(snapshot)


def test_partial_shortcut_is_rejected_even_after_a_terminal_held_jog():
    rig=NS(operation_generation=1,busy='planning',hold_active=False,hold_seq=0,
           hold_terminal_segment=True,emit=Mock())
    result=NS(error_code=NS(val=1),fraction=.6,solution=NS(joint_trajectory=path([0,20,40])))
    Bridge._plan_result(rig,NS(result=lambda:result),5,target(),1)
    assert rig.plan is None
    event=rig.emit.call_args.args[0]
    assert event['ok'] is False and '未全部可达' in event['message']


def test_completion_event_waits_for_fresh_stopped_telemetry(monkeypatch):
    import agx_arm_bridge.relative_shortcuts as module
    clock=[10.]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    arm=NS(submit=Mock())
    process=ResidentShortcut(arm,'relative_base_x90',{})
    snap={'execution_ready':True,'telemetry':{'fresh':True,'busy':'verifying','p':target()['p'],'q':target()['q']},
          'xyz_operation':{'seq':process.seq,'phase':'done','target':target()}}
    arm.snapshot=lambda:snap
    assert process.poll() is None
    snap['telemetry']['busy']=None
    assert process.poll()==0


def test_done_without_arrival_fails_closed_after_bounded_feedback_wait(monkeypatch):
    import agx_arm_bridge.relative_shortcuts as module
    clock=[10.]
    monkeypatch.setattr(module.time,'monotonic',lambda:clock[0])
    arm=NS(submit=Mock())
    process=ResidentShortcut(arm,'relative_base_x90',{})
    arm.snapshot=lambda:{'xyz_operation':{'seq':process.seq,'phase':'done','target':target()}}
    assert process.poll() is None
    clock[0]+=2.1
    assert process.poll()==1
    assert arm.submit.call_args.args[0]['cmd']=='stop'


@pytest.mark.parametrize('distance',[.1,1.,15.,37.5,100.])
def test_custom_distance_and_duration(distance):
    target,duration,_=shortcut_target([.2,.1,.3],[0,0,0,1],'relative_base_x',distance)
    assert target['p']==pytest.approx([.2+distance/1000,.1,.3])
    assert duration==pytest.approx(distance/5.)


@pytest.mark.parametrize('distance',[None,True,False,'15',0,-1,.099,100.001,float('nan'),float('inf')])
def test_invalid_distance_never_creates_target(distance):
    with pytest.raises(ValueError):shortcut_target([0,0,0],[0,0,0,1],'relative_base_x',distance)


@pytest.mark.parametrize('action',['relative_base_z90','relative_base_x15'])
def test_retired_actions_are_rejected_instead_of_reinterpreted(action):
    with pytest.raises(ValueError):shortcut_target([0,0,0],[0,0,0,1],action,15)


def test_small_distance_requires_correspondingly_small_arrival_error():
    arm=NS(submit=Mock())
    process=ResidentShortcut(arm,'relative_base_x',{'distance_mm':.1})
    snapshot={'execution_ready':True,'telemetry':{'fresh':True,'p':[0,0,0],'q':[0,0,0,1]},
              'xyz_operation':{'seq':process.seq,'phase':'done',
                'target':{'p':[.0001,0,0],'q':[0,0,0,1]},'position_tolerance':.00005}}
    arm.snapshot=lambda:snapshot
    assert process.poll() is None
    snapshot['telemetry']['p']=[.0001,0,0]
    assert process.poll()==0

@pytest.mark.parametrize('distance',[.1,5,15,100])
def test_backward_is_negative_base_x_with_positive_duration(distance):
    q=R.from_euler('xyz',[.8,.6,1.2]).as_quat().tolist()
    result,duration,points=shortcut_target([.2,-.1,.3],q,'relative_base_x_back',distance)
    assert result['p']==pytest.approx([.2-distance/1000.,-.1,.3])
    assert result['q']==pytest.approx(q)
    assert duration==distance/5. and not points

@pytest.mark.parametrize('distance',[None,True,-1,0,100.001,float('nan'),float('inf')])
def test_backward_rejects_invalid_distance(distance):
    with pytest.raises(ValueError):
        shortcut_target([0,0,0],[0,0,0,1],'relative_base_x_back',distance)

def test_negative_x_rotation_is_base_axis_and_round_trips():
    initial=R.from_euler('xyz',[.8,.6,1.2])
    result,duration,points=shortcut_target([.2,.1,.3],initial.as_quat(),'relative_base_x_minus90')
    assert duration==9. and len(points)==45
    for i,point in enumerate(points,1):
        expected=R.from_rotvec([-math.radians(i*2),0,0])*initial
        assert (expected.inv()*R.from_quat(point['q'])).magnitude()<1e-12
        assert point['p']==[.2,.1,.3]
    validate_x_path(path(range(0,-91,-2)),result,MODEL,direction=-1)
    restored,_,_=shortcut_target(result['p'],result['q'],'relative_base_x90')
    assert (initial.inv()*R.from_quat(restored['q'])).magnitude()<1e-12

@pytest.mark.parametrize('angles',[[0,30,90],[0,-40,-20,-90],[0,-91,-90],[0,-20,-40]])
def test_negative_rotation_rejects_wrong_direction_reversal_and_partial(angles):
    result,_,_=shortcut_target([.2,.1,.3],R.from_euler('xyz',[.8,.6,1.2]).as_quat(),'relative_base_x_minus90')
    with pytest.raises(ValueError):validate_x_path(path(angles),result,MODEL,direction=-1)
