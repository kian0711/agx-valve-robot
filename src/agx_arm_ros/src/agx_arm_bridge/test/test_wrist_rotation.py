import math
import copy
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from agx_arm_bridge.wrist_rotation import wrist_target, validate_wrist_path, ResidentWristRotation, WRIST_ROTATIONS, RETIRED_ROTATIONS
from agx_arm_bridge.arm_bridge import JOINT_LIMITS
from agx_arm_bridge.arm_application import ArmApplication
from agx_arm_bridge.saved_pose import SavedPoseControl


def actual(q=0.):
    return dict(zip(JOINT_LIMITS,[0.,.2,0.,1.,0.,0.,q]))

def trajectory(a,t):
    return NS(joint_names=list(a),points=[NS(positions=[a[n]+f*(t[n]-a[n]) for n in a],velocities=[0.]*7,accelerations=[0.]*7) for f in (0.,.25,.5,.75,1.)])

@pytest.mark.parametrize('action,start,direction', [('gripper_wrist_plus90',-.2,1),('gripper_wrist_minus90',.2,-1)])
def test_exact_relative_rotation_only_last_joint(action,start,direction):
    a=actual(start);t=wrist_target(a,action,JOINT_LIMITS)
    assert t['joint7']==pytest.approx(start+direction*math.pi/2)
    assert all(t[n]==a[n] for n in a if n!='joint7')
    validate_wrist_path(trajectory(a,t),a,t)

@pytest.mark.parametrize('action,start',[('gripper_wrist_plus90',.2),('gripper_wrist_minus90',-.2)])
def test_no_clamp_wrap_or_whole_arm_fallback(action,start):
    a=actual(start)
    with pytest.raises(ValueError,match='不足 90'):wrist_target(a,action,JOINT_LIMITS)
    assert a==actual(start)

@pytest.mark.parametrize('invalid',[float('nan'),float('inf'),True,2.])
def test_invalid_start_rejected(invalid):
    with pytest.raises(ValueError):wrist_target(actual(invalid),'gripper_wrist_plus90',JOINT_LIMITS)

@pytest.mark.parametrize('fault',['other_joint','other_velocity','other_acceleration','reverse','overshoot','partial','nan'])
def test_path_rejects_unwanted_motion(fault):
    a=actual(-.2);t=wrist_target(a,'gripper_wrist_plus90',JOINT_LIMITS);tr=trajectory(a,t)
    if fault=='other_joint':tr.points[2].positions[0]+=.001
    if fault=='other_velocity':tr.points[2].velocities[0]=.001
    if fault=='other_acceleration':tr.points[2].accelerations[1]=.001
    if fault=='reverse':tr.points[2].positions[6]=a['joint7']+.01
    if fault=='overshoot':tr.points[2].positions[6]=t['joint7']+.1
    if fault=='partial':tr.points.pop()
    if fault=='nan':tr.points[2].positions[6]=float('nan')
    with pytest.raises(ValueError):validate_wrist_path(tr,a,t)

@pytest.mark.parametrize('action',sorted(RETIRED_ROTATIONS))
def test_cached_old_xyz_request_cannot_move(action):
    with pytest.raises(ValueError,match='已停用'):
        ArmApplication.start_xyz(NS(),{'shortcut':action},True)


def adapter():
    state={'execution_ready':True,'telemetry':{'fresh':True,'error':0,'joints':actual(-.2)}}
    arm=NS(snapshot=lambda:state,submit=Mock())
    process=ResidentWristRotation(arm,'gripper_wrist_plus90',{})
    return process,arm,state

def test_adapter_one_request_and_real_joint_verification():
    p,arm,s=adapter()
    assert arm.submit.call_args.args[0]['cmd']=='saved_pose_move'
    assert arm.submit.call_args.args[0]['pose_id']=='gripper_wrist_plus90'
    s['saved_pose']={'seq':p.seq,'phase':'done'}
    assert not p.verified(s)
    s['telemetry']['joints']=dict(p.target)
    assert p.poll()==0 and p.verified(s)
    assert p.poll()==0 and arm.submit.call_count==1

@pytest.mark.parametrize('fault',['stale','other_joint','not_ready','error','wrong_seq','moving'])
def test_completion_needs_fresh_target_and_idle(fault):
    p,arm,s=adapter();s['telemetry']['joints']=dict(p.target);s['saved_pose']={'seq':p.seq,'phase':'done'}
    if fault=='stale':s['telemetry']['fresh']=False
    if fault=='other_joint':s['telemetry']['joints']['joint3']+=.01
    if fault=='not_ready':s['execution_ready']=False
    if fault=='error':s['telemetry']['error']=1
    if fault=='wrong_seq':s['saved_pose']['seq']+=1
    if fault=='moving':s['telemetry']['controller_active']=True
    assert not p.verified(s)

def test_stop_latches_and_prevents_resubmission():
    p,arm,s=adapter();p.send_signal(None)
    assert p.poll()==1 and arm.submit.call_count==2
    assert arm.submit.call_args.args[0]['cmd']=='stop'

def test_planning_rejection_reported_without_retry():
    p,arm,s=adapter();s['event']={'seq':p.seq,'type':'error','message':'碰撞检查失败'}
    assert p.poll()==1 and p.message=='碰撞检查失败'
    assert arm.submit.call_count==2

def test_saved_pose_request_constrains_first_six_joints():
    from sensor_msgs.msg import JointState
    a=actual(-.2);a['gripper']=.02;future=Mock();client=Mock();client.service_is_ready.return_value=True;client.call_async.return_value=future
    rig=NS(recovery_active=True,_healthy=lambda **kw:dict(a),sequence_cancelled=lambda *args:False,
        saved_pose_active=False,xyz_active=False,busy=None,hold_active=False,arm_action_active=False,
        gripper_action_active=False,gripper_busy=False,workflow_owner=None,teach_active=False,
        teach_pending=False,reseed_required=False,workflow_sample=lambda:{'execution_ready':True},
        joint_plan_client=client,joints=JointState(name=list(a),position=list(a.values())),operation_generation=0)
    SavedPoseControl.start_saved_pose(rig,{'pose_id':'gripper_wrist_plus90','client':'dog_ops_recovery','seq':7,'speed_deg_s':100})
    req=client.call_async.call_args.args[0].motion_plan_request
    assert {c.joint_name for c in req.path_constraints.joint_constraints}==set(a)-{'joint7','gripper'}
    assert all(c.position==a[c.joint_name] and c.tolerance_above<=1e-7 for c in req.path_constraints.joint_constraints)
    assert rig.saved_pose_operation['speed_deg_s']==10.
    assert rig.saved_pose_target==wrist_target(a,'gripper_wrist_plus90',JOINT_LIMITS)


@pytest.mark.parametrize('action',list(WRIST_ROTATIONS))
def test_urdf_boundary_roundoff_does_not_reject_zero_start(action):
    a=actual();a['gripper']=.02
    target=wrist_target(a,action,JOINT_LIMITS)
    assert len(target)==7 and 'gripper' not in target
    assert abs(abs(target['joint7'])-math.pi/2)<1e-7
