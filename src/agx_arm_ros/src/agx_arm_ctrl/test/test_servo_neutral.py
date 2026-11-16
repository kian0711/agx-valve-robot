"""Neutral cancels queued motion and stays leased; explicit stops remain final."""
from types import ModuleType,SimpleNamespace as S
import sys

import pytest
from agx_arm_ctrl.rolling_segment import RollingSegment
from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter
from test_servo_tracking import methods


def fixture(monkeypatch):
    trace=ModuleType('agx_studio_common.stop_trace');trace.stamp_target=lambda *a,**k:None
    monkeypatch.setitem(sys.modules,'agx_studio_common.stop_trace',trace)
    now=[.02];actual=[0.]*7;sent=[];halted=[];names=[f'joint{i}' for i in range(1,8)]
    n=S(servo_active=True,drag_teach_active=False,servo_lease_at=.02,servo_packet_at=0.,
        servo_sample_at=.01,servo_started_at=0.,arm_joint_names=names,
        arm_limits=dict.fromkeys(names,(-1.,1.)),arm_velocity_limits=dict.fromkeys(names,1.),
        servo_segment=RollingSegment([.012]*7,0.),servo_velocity_filter=ServoVelocityFilter(7),
        servo_diagnostics=dict(start_q=[0.]*7,last_segment_target_q=[.012]*7,last_command_q=[.012]*7))
    for _ in range(100):n.servo_velocity_filter.update([.1]*7,.02)
    def halt(reason):halted.append(reason);n.servo_active=False;n.servo_segment=None
    n._halt_servo=halt
    n.agx_arm=S(get_joint_angles=lambda:S(hz=100,msg=actual[:]),get_arm_status=lambda:S(hz=100,msg=S(arm_status=0)),move_j=lambda q:sent.append(q[:]))
    receive,tick=methods(now)
    def packet(velocity):
        return S(joint_names=names,header=S(stamp=S(sec=0,nanosec=0)),points=[S(positions=actual[:],velocities=[velocity]*7,time_from_start=S(sec=0,nanosec=20000000))])
    return n,now,actual,sent,halted,receive,tick,packet


def test_neutral_holds_measured_pose_without_chasing_old_target_and_resumes(monkeypatch):
    n,now,actual,sent,halted,receive,tick,packet=fixture(monkeypatch)
    receive(n,packet(0.))
    assert not sent and n.servo_neutral and n.servo_segment is None
    for i in range(3,61):
        now[0]=i*.01;n.servo_lease_at=now[0];tick(n)
        actual[:]=[.0001]*7  # Noise must not make the latched hold drift.
    assert not halted and sent and all(q==[0.]*7 for q in sent)
    now[0]=.61;n.servo_lease_at=.61;receive(n,packet(-.1))
    assert not halted and not n.servo_neutral and n.servo_segment is not None
    for i in range(62,70):now[0]=i*.01;n.servo_lease_at=now[0];tick(n)
    assert not halted and sent[-1][0]<0


@pytest.mark.parametrize('failure',['lease','feedback','limit','closed'])
def test_neutral_hold_cannot_override_failed_gate(monkeypatch,failure):
    n,now,actual,sent,halted,receive,tick,packet=fixture(monkeypatch)
    receive(n,packet(0.));now[0]=.03;tick(n);count=len(sent)
    now[0]=.04
    if failure=='lease':n.servo_lease_at=-1.
    if failure=='feedback':n.agx_arm.get_joint_angles=lambda:None
    if failure=='limit':n.servo_hold_q=[1.01]*7
    if failure=='closed':n.servo_active=False
    tick(n)
    assert len(sent)==count
    assert bool(halted)==(failure!='closed')
    n.servo_active=False;receive(n,packet(-.1));tick(n);assert len(sent)==count


def test_direct_reversal_brakes_old_lead_before_reverse_without_closing_gate(monkeypatch):
    n,now,actual,sent,halted,receive,tick,packet=fixture(monkeypatch)
    receive(n,packet(-.1))
    assert n.servo_active and n.servo_neutral and not n.servo_hold_zero
    assert n.servo_diagnostics['hold_reason']=='direction_reversal' and not sent
    now[0]=.03;n.servo_lease_at=.03;tick(n)
    assert sent[-1]==[0.]*7  # Never chase the previous +.012 rad target.
    now[0]=.04;n.servo_lease_at=.04;receive(n,packet(-.1))
    for i in range(5,14):now[0]=i*.01;n.servo_lease_at=now[0];tick(n)
    assert not halted and n.servo_active and sent[-1][0]<0
    assert all(q[0]<=0 for q in sent)


@pytest.mark.parametrize('explicit_zero',[True,False])
def test_only_explicit_zero_hold_can_outlive_servo_packets_with_fresh_lease(monkeypatch,explicit_zero):
    import ast
    from pathlib import Path
    n,now,actual,sent,halted,receive,tick,packet=fixture(monkeypatch)
    receive(n,packet(0. if explicit_zero else -.1))
    source=Path(__file__).resolve().parents[1]/'agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    fn=next(v for v in ast.walk(ast.parse(source.read_text())) if isinstance(v,ast.FunctionDef) and v.name=='_servo_watchdog')
    scope={'time':S(monotonic=lambda:now[0])};exec(compile(ast.Module(body=[fn],type_ignores=[]),str(source),'exec'),scope)
    now[0]=.7;n.servo_lease_at=.7;scope['_servo_watchdog'](n)
    assert bool(halted) is not explicit_zero
    if explicit_zero:
        now[0]=1.;scope['_servo_watchdog'](n)
        assert halted  # Losing the lease always closes even a neutral hold.
