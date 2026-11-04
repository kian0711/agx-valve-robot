import importlib.util
import math
import sys
import types
from pathlib import Path
from unittest.mock import Mock
import pytest

@pytest.fixture
def env(monkeypatch):
    path=Path(__file__).parents[1]/'agx_arm_bridge'/'limit_recovery.py'
    spec=importlib.util.spec_from_file_location('recovery_under_test',path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    limits={f'joint{i}':(-1.,1.) for i in range(1,8)}
    parent=types.ModuleType('agx_arm_bridge');parent.__path__=[]
    bridge=types.ModuleType('agx_arm_bridge.arm_bridge');bridge.JOINT_LIMITS=limits
    monkeypatch.setitem(sys.modules,'agx_arm_bridge',parent)
    monkeypatch.setitem(sys.modules,'agx_arm_bridge.arm_bridge',bridge)
    a=m.LimitRecovery();a.init_limit_recovery()
    a.saved_pose_active=False;a.saved_pose_operation={};a.enabled_result=True
    for k in ('teach_active','teach_pending','reseed_required','workflow_owner','busy','hold_active','arm_action_active','gripper_action_active','gripper_busy','recovery_active','stop_verifying'):
        setattr(a,k,False)
    a.status=types.SimpleNamespace(ctrl_mode=1)
    a.limit_recovery_permitted=lambda:True
    actual=dict.fromkeys(limits,0.);actual['joint2']=-1.
    a._healthy=lambda **kw:actual.copy()
    a.workflow_sample=lambda:{'execution_ready':True}
    a.start_saved_pose=Mock();a.receive=Mock()
    clock=[10.];monkeypatch.setattr(m.time,'monotonic',lambda:clock[0])
    return m,a,actual,clock

def test_stale_feedback_recovers_after_cooldown_and_stability(env):
    m,a,actual,clock=env
    healthy=a._healthy;a._healthy=Mock(side_effect=ValueError('stale'))
    a.tick_limit_recovery()
    assert not a._limit_attempted and a.limit_recovery['phase']=='waiting'
    a._healthy=healthy;clock[0]=10.9;a.tick_limit_recovery();a.start_saved_pose.assert_not_called()
    clock[0]=11.1;a.tick_limit_recovery();a.start_saved_pose.assert_not_called()
    clock[0]=11.46;a.tick_limit_recovery()
    assert a.start_saved_pose.call_count==1 and a._limit_attempted

def test_submitted_failure_does_not_auto_retry(env):
    m,a,actual,clock=env
    a.start_saved_pose.side_effect=ValueError('planning rejected')
    a.tick_limit_recovery();clock[0]=10.4;a.tick_limit_recovery()
    clock[0]=20.;a.tick_limit_recovery()
    assert a.start_saved_pose.call_count==1
    assert a.limit_recovery['phase']=='failed'

def test_large_excess_reports_manual_recovery(env):
    m,a,actual,clock=env;actual['joint7']=1.12
    a.joints=types.SimpleNamespace(name=list(actual),position=list(actual.values()));a.joints_at=10.
    with pytest.raises(ValueError,match='超出自动微退范围'):a.assert_limits_ready()
    a.start_saved_pose.assert_not_called()

def test_interlocks_prevent_automatic_motion(env):
    m,a,actual,clock=env;a.stop_verifying=True
    a.tick_limit_recovery();clock[0]=20.;a.tick_limit_recovery()
    a.start_saved_pose.assert_not_called()
