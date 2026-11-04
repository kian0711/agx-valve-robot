import math,types
from unittest.mock import patch
import pytest
from valve_detector.limit_recovery import retreat_target,validate_retreat_path,LimitRecovery
from valve_detector.arm_bridge import JOINT_LIMITS
NS=types.SimpleNamespace

def test_target_is_inward_and_only_boundary_joints_change():
 a=dict.fromkeys(JOINT_LIMITS,0.);a['joint2']=-1.7415;a['joint7']=math.pi/2
 t=retreat_target(a,JOINT_LIMITS)
 assert t['joint2']>a['joint2'] and t['joint7']<a['joint7']
 assert all(t[n]==a[n] for n in ['joint1','joint3','joint4','joint5','joint6'])
 assert all(JOINT_LIMITS[n][0]<q<JOINT_LIMITS[n][1] for n,q in t.items())

@pytest.mark.parametrize('q',[float('nan'),float('inf'),-1.75])
def test_unsafe_start_rejected(q):
 a=dict.fromkeys(JOINT_LIMITS,0.);a['joint2']=q
 if not math.isfinite(q):
  with pytest.raises(ValueError):retreat_target(a,JOINT_LIMITS)
 else:
  target=retreat_target(a,JOINT_LIMITS)
  trajectory=NS(joint_names=list(JOINT_LIMITS),points=[NS(positions=list(a.values())),NS(positions=list(target.values()))])
  with pytest.raises(ValueError,match='自动回退范围'):validate_retreat_path(trajectory,a,target)

def test_no_retreat_when_inside():assert retreat_target(dict.fromkeys(JOINT_LIMITS,0.),JOINT_LIMITS) is None

def test_detour_rejected():
 a=dict.fromkeys(JOINT_LIMITS,0.);a['joint2']=-1.741
 target=retreat_target(a,JOINT_LIMITS)
 tr=NS(joint_names=list(JOINT_LIMITS),points=[NS(positions=list(a.values())),NS(positions=list(target.values()))])
 validate_retreat_path(tr,a,target)
 tr.points[1].positions[2]=.005
 with pytest.raises(ValueError):validate_retreat_path(tr,a,target)


def test_partial_retreat_trajectory_is_rejected():
 actual=dict.fromkeys(JOINT_LIMITS,0.);actual['joint2']=-1.741
 target=retreat_target(actual,JOINT_LIMITS)
 partial=NS(joint_names=['joint1','joint2'],points=[NS(positions=[0.,-1.741])])
 with pytest.raises(ValueError,match='完整七关节'):validate_retreat_path(partial,actual,target)


def test_automatic_retreat_waits_for_stability_and_runs_once():
 class Arm(LimitRecovery):pass
 a=Arm();a.init_limit_recovery();a.saved_pose_operation={};a.saved_pose_active=False;a.enabled_result=True
 for k in ['teach_active','teach_pending','reseed_required','workflow_owner','busy','hold_active','arm_action_active','gripper_action_active','gripper_busy','recovery_active','stop_verifying']:setattr(a,k,False)
 a.limit_recovery_permitted=lambda:True;a.status=NS(ctrl_mode=1)
 actual=dict.fromkeys(JOINT_LIMITS,0.);actual['joint2']=-1.741
 a._healthy=lambda **kwargs:actual;a.workflow_sample=lambda:{'execution_ready':True};calls=[];a.start_saved_pose=lambda data,**kw:calls.append((data,kw));a.receive=lambda e:None
 with patch('valve_detector.limit_recovery.time.monotonic',return_value=10.) as clock:
  a.tick_limit_recovery()
  clock.return_value=10.34;a.tick_limit_recovery();assert not calls
  clock.return_value=10.36;a.tick_limit_recovery()
  clock.return_value=10.8;a.tick_limit_recovery()
 assert len(calls)==1 and calls[0][0]['speed_deg_s']==1.
 assert a._limit_attempted
