import ast
from pathlib import Path
from types import SimpleNamespace as S
import math
import pytest
from agx_arm_ctrl.rolling_segment import RollingSegment
from agx_arm_ctrl.servo_guard import validate_servo_stream_setpoint, CONTINUOUS_FEEDBACK_LEASH_RAD


def test_replacement_preserves_position_and_velocity_and_stops_at_finite_target():
    segment=RollingSegment([0.]*7,0.)
    for i in range(1,101):
        t=i*.02
        before=segment.sample(t)
        target=[i*.0002]*7
        segment.replace(target,t,before[0],[(-1.,1.)]*7,[1.]*7)
        after=segment.sample(t)
        assert after[0]==pytest.approx(before[0],abs=1e-12)
        assert after[1]==pytest.approx(before[1],abs=1e-12)
    q,v=segment.sample(3.)
    assert q==pytest.approx(target)
    assert v==pytest.approx([0.]*7)
    assert segment.sample(100.)==(q,v)


def test_whole_curve_limits_and_reversal():
    segment=RollingSegment([0.]*7,0.)
    for i in range(1,160):
        t=i*.02
        start,_=segment.sample(t)
        target=[.001*math.sin(i*.1)]*7
        segment.replace(target,t,start,[(-.01,.01)]*7,[.2]*7)
        for k in range(101):
            q,v=segment.sample(t+k*segment.duration/100)
            assert all(-.01<=p<=.01 and abs(p-a)<=.02 for p,a in zip(q,start))
            assert all(abs(x)<=.2+1e-10 for x in v)


@pytest.mark.parametrize('target', [[.021]*7,[float('nan')]*7,[0.]*6])
def test_rejected_plan_preserves_previous_segment(target):
    s=RollingSegment([0.]*7,0.)
    before=s.sample(.02)
    with pytest.raises(ValueError):s.replace(target,.02,[0.]*7,[(-1.,1.)]*7,[1.]*7)
    assert s.sample(.02)==before


def method(name, clock):
    source=Path(__file__).resolve().parents[1]/'agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree=ast.parse(source.read_text())
    fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    ns={'time':S(monotonic=lambda:clock[0]),'validate_servo_stream_setpoint':validate_servo_stream_setpoint,
        'CONTINUOUS_FEEDBACK_LEASH_RAD':CONTINUOUS_FEEDBACK_LEASH_RAD}
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),ns)
    return ns[name]


@pytest.mark.parametrize('case',['closed','lease','packet','delay','feedback','leash'])
def test_sampler_never_writes_with_failed_gate(case):
    clock=[.03]; sent=[]; halted=[]
    segment=RollingSegment([0.]*7,0.)
    names=[f'joint{i}' for i in range(1,8)]
    node=S(servo_active=case!='closed',servo_segment=segment,drag_teach_active=False,
           servo_lease_at=-1. if case=='lease' else .02,
           servo_packet_at=-1. if case=='packet' else .02,
           servo_sample_at=-1. if case=='delay' else .02,
           arm_joint_names=names,arm_limits=dict.fromkeys(names,(-1.,1.)),
           arm_velocity_limits=dict.fromkeys(names,1.),
           servo_diagnostics={'start_q':[0.]*7},_halt_servo=halted.append)
    node.agx_arm=S(get_joint_angles=lambda:None if case=='feedback' else S(hz=100,msg=[.1 if case=='leash' else 0.]*7),
                   get_arm_status=lambda:S(hz=100,msg=S(arm_status=0)),move_j=sent.append)
    method('_servo_sample',clock)(node)
    assert not sent
    assert bool(halted)==(case!='closed')


def test_input_callback_has_no_hardware_write():
    source=Path(__file__).resolve().parents[1]/'agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree=ast.parse(source.read_text())
    fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_servo_trajectory')
    assert not any(isinstance(n,ast.Attribute) and n.attr=='move_j' for n in ast.walk(fn))

def test_sampler_emits_interpolated_samples_and_stops_after_gate_closed(monkeypatch):
    import sys
    import types
    stub=types.ModuleType('agx_studio_common.stop_trace')
    stub.stamp_target=lambda *args,**kw:None
    monkeypatch.setitem(sys.modules,'agx_studio_common',types.ModuleType('agx_studio_common'))
    monkeypatch.setitem(sys.modules,'agx_studio_common.stop_trace',stub)
    clock=[.01]; sent=[]; halted=[]; names=[f'joint{i}' for i in range(1,8)]
    segment=RollingSegment([0.]*7,0.)
    segment.replace([.0006]*7,0.,[0.]*7,[(-1.,1.)]*7,[1.]*7)
    node=S(servo_active=True,servo_segment=segment,drag_teach_active=False,
           servo_lease_at=0.,servo_packet_at=0.,servo_sample_at=0.,arm_joint_names=names,
           arm_limits=dict.fromkeys(names,(-1.,1.)),arm_velocity_limits=dict.fromkeys(names,1.),
           servo_diagnostics={'start_q':[0.]*7},_halt_servo=halted.append)
    node.agx_arm=S(get_joint_angles=lambda:S(hz=100,msg=[0.]*7),
                   get_arm_status=lambda:S(hz=100,msg=S(arm_status=0)),move_j=sent.append)
    tick=method('_servo_sample',clock)
    for i in range(1,11):
        clock[0]=i*.01;tick(node)
    assert not halted and len(sent)==10
    assert all(sent[i][0]<sent[i+1][0] for i in range(9))
    assert sent[-1]==pytest.approx([.0006]*7)
    assert node.servo_diagnostics['sample_velocity']==pytest.approx([0.]*7)
    node.servo_active=False
    clock[0]=.11;tick(node)
    assert len(sent)==10

def test_acceleration_continuity_at_every_replan_and_finite_stop():
    s=RollingSegment([0.]*7,0.)
    for i in range(1,201):
        t=i*.02
        before=s.state(t)
        target=[.003*math.sin(i*.025)]*7
        s.replace(target,t,before[0],[(-1.,1.)]*7,[1.]*7)
        after=s.state(t)
        for expected,actual in zip(before,after):
            assert actual==pytest.approx(expected,abs=1e-10)
    q,v,a=s.state(10.)
    assert q==pytest.approx(target)
    assert v==pytest.approx([0.]*7,abs=1e-12)
    assert a==pytest.approx([0.]*7,abs=1e-12)


def test_position_velocity_and_acceleration_derivatives_agree():
    s=RollingSegment([0.]*7,0.)
    s.replace([.001]*7,0.,[0.]*7,[(-1.,1.)]*7,[1.]*7)
    for t in [.005,.015,.025,.035,.045,.055]:
        qm,vm,_=s.state(t-1e-6)
        qp,vp,_=s.state(t+1e-6)
        _,v,a=s.state(t)
        assert [(x-y)/2e-6 for x,y in zip(qp,qm)]==pytest.approx(v,rel=1e-7)
        assert [(x-y)/2e-6 for x,y in zip(vp,vm)]==pytest.approx(a,rel=1e-7)


def test_cached_evaluation_matches_bernstein_reference():
    from agx_arm_ctrl.rolling_segment import _bernstein
    import random
    rng=random.Random(19)
    s=RollingSegment([1.2,-1.8,.7,-.2,.5,2.3,-2.1],0.)
    for i in range(1,100):
        now=i*.02
        actual=s.state(now)[0]
        target=[q+rng.uniform(-.0003,.0003) for q in actual]
        s.replace(target,now,actual,[(-3.,3.)]*7,[1.]*7)
        for u in [0.,.01,.2,.51,.9,.999,1.]:
            q,v,a=s.state(now+u*s.duration)
            for j,p in enumerate(s.controls):
                dv=[5*(y-x)/s.duration for x,y in zip(p,p[1:])]
                da=[4*(y-x)/s.duration for x,y in zip(dv,dv[1:])]
                assert q[j]==pytest.approx(_bernstein(p,u),abs=1e-12)
                assert v[j]==pytest.approx(_bernstein(dv,u),abs=1e-10)
                assert a[j]==pytest.approx(_bernstein(da,u),abs=1e-8)
