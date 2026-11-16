"""Real driver callbacks with synthetic XYZ corrections; never opens a device."""
import ast
import math
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as S

import pytest

from agx_arm_ctrl.servo_cartesian_intent import CartesianCommandIntent
from agx_arm_ctrl.servo_guard import (CONTINUOUS_FEEDBACK_LEASH_RAD,
    validate_servo_stream_setpoint, anchored_servo_stream_target)
from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter
from agx_arm_ctrl.rolling_segment import RollingSegment


def test_intent_changes_on_direction_or_neutral_not_throttle():
    intent=CartesianCommandIntent()
    intent.update([.01,0,0],[0,0,0],1.)
    assert intent.snapshot(1.)==((.01,0,0),1)
    intent.update([.02,0,0],[0,0,0],1.02)
    assert intent.revision==1
    intent.update([0,0,0],[0,0,0],1.04)
    assert intent.snapshot(1.04)==((0,0,0),2)
    intent.update([-.01,0,0],[0,0,0],1.06)
    assert intent.revision==3
    intent.update([0,0,0],[0,.1,0],1.08)
    assert intent.snapshot(1.08) is None  # RPY keeps its existing behavior.


@pytest.mark.parametrize('linear,angular,now',[
    ([float('nan'),0,0],[0,0,0],1.02),([0,0],[0,0,0],1.02),
    ([0,0,0],[float('inf'),0,0],1.02),([0,0,0],[0,0,0],1.)])
def test_bad_input_does_not_replace_valid_intent(linear,angular,now):
    intent=CartesianCommandIntent();intent.update([.01,0,0],[0,0,0],1.)
    before=vars(intent).copy()
    with pytest.raises(ValueError):intent.update(linear,angular,now)
    assert vars(intent)==before


def harness(monkeypatch):
    trace=ModuleType('agx_studio_common.stop_trace');trace.stamp_target=lambda *args,**kw:None
    monkeypatch.setitem(sys.modules,'agx_studio_common.stop_trace',trace)
    source=Path(__file__).resolve().parents[1]/'agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    names=['_servo_trajectory','_servo_sample','_servo_watchdog','_servo_cartesian_command']
    fns=[n for n in ast.walk(ast.parse(source.read_text())) if isinstance(n,ast.FunctionDef) and n.name in names]
    clock=[0.];actual=[0.]*7;command=[0.]*7;sent=[];halted=[]
    scope=dict(time=S(monotonic=lambda:clock[0]),math=math,RollingSegment=RollingSegment,
        validate_servo_stream_setpoint=validate_servo_stream_setpoint,
        anchored_servo_stream_target=anchored_servo_stream_target,
        CONTINUOUS_FEEDBACK_LEASH_RAD=CONTINUOUS_FEEDBACK_LEASH_RAD)
    exec(compile(ast.Module(body=fns,type_ignores=[]),str(source),'exec'),scope)
    joints=[f'joint{i}' for i in range(1,8)]
    n=S(servo_active=True,drag_teach_active=False,servo_lease_at=0.,servo_packet_at=0.,
        servo_started_at=0.,servo_sample_at=0.,arm_joint_names=joints,
        arm_limits=dict.fromkeys(joints,(-3.,3.)),arm_velocity_limits=dict.fromkeys(joints,1.),
        servo_diagnostics={'start_q':[0.]*7},servo_velocity_filter=ServoVelocityFilter(7),
        servo_segment=None,servo_neutral=False,servo_hold_zero=False,servo_hold_q=None,
        servo_cartesian_intent=CartesianCommandIntent(),servo_cartesian_revision=None,
        servo_cartesian_axes=None,servo_xyz_reversal=None)
    def halt(reason):halted.append(reason);n.servo_active=False;n.servo_segment=None;n.servo_neutral=False
    def send(q):command[:]=q;sent.append(q)
    n._halt_servo=halt
    n.agx_arm=S(get_joint_angles=lambda:S(hz=100,msg=actual[:]),
        get_arm_status=lambda:S(hz=100,msg=S(arm_status=0)),move_j=send)
    def receive(v):
        point=S(positions=[a+b*.02 for a,b in zip(actual,v)],velocities=v,
                time_from_start=S(sec=0,nanosec=20000000))
        scope['_servo_trajectory'](n,S(joint_names=joints,points=[point],header=S(stamp=S(sec=0,nanosec=0))))
    return S(n=n,clock=clock,actual=actual,command=command,sent=sent,halted=halted,receive=receive,methods=scope)


def run_motion(h,steps=60):
    for i in range(1,steps+1):
        h.clock[0]=i*.01;h.n.servo_lease_at=h.clock[0]
        if i%2==0:
            h.n.servo_cartesian_intent.update([.02,0,0],[0,0,0],h.clock[0])
            # Servo position tracking briefly corrects opposite to the still
            # positive XYZ input. It is not an operator direction change.
            rate=-.05 if i%20 in (0,2) else .1
            h.receive([rate,-rate*.5]+[0.]*5)
        if i>2:h.methods['_servo_sample'](h.n)
        h.actual[:]=[a+(b-a)*.15 for a,b in zip(h.actual,h.command)]
        assert not h.halted


def test_steady_xyz_survives_opposite_joint_corrections_without_braking(monkeypatch):
    h=harness(monkeypatch);run_motion(h)
    assert h.n.servo_diagnostics['velocity_filter_reversals']==0
    assert not h.n.servo_neutral and h.n.servo_diagnostics.get('neutral_sdk_frames',0)==0
    assert h.actual[0]>.01
    assert all(abs(c-a)<CONTINUOUS_FEEDBACK_LEASH_RAD for c,a in zip(h.command,h.actual))


def test_operator_neutral_discards_lead_despite_late_nonzero_servo_frame(monkeypatch):
    h=harness(monkeypatch);run_motion(h,40)
    h.clock[0]+=.02;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([0,0,0],[0,0,0],h.clock[0]);h.receive([.1,-.05]+[0.]*5)
    assert h.n.servo_neutral and h.n.servo_hold_zero
    assert h.n.servo_diagnostics['hold_reason']=='operator_neutral'
    h.clock[0]+=.01;h.methods['_servo_sample'](h.n)
    assert h.sent[-1]==pytest.approx(h.actual)
    assert h.n.servo_velocity_filter.second==[0.]*7


def test_real_xyz_reversal_clears_old_velocity_and_target(monkeypatch):
    h=harness(monkeypatch);run_motion(h,40)
    h.clock[0]+=.02;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0]);h.receive([-.1,.05]+[0.]*5)
    assert h.n.servo_neutral and not h.n.servo_hold_zero
    assert h.n.servo_diagnostics['hold_reason']=='operator_direction_change'
    assert h.n.servo_segment is None and h.n.servo_velocity_filter.second==[0.]*7
    h.clock[0]+=.01;h.methods['_servo_sample'](h.n)
    anchor=h.sent[-1][0]
    h.clock[0]+=.01;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0]);h.receive([-.1,.05]+[0.]*5)
    assert h.n.servo_diagnostics['filtered_velocity'][0]<0
    assert h.n.servo_diagnostics['last_segment_target_q'][0]<anchor


def test_queued_direction_changes_compare_with_consumed_intent(monkeypatch):
    h=harness(monkeypatch);run_motion(h,40)
    # Both input callbacks arrive before the next trajectory. Effective intent
    # is still +X; the intermediate -X must not arm a negative-output wait.
    h.clock[0]+=.01
    h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0])
    h.clock[0]+=.01;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([.02,0,0],[0,0,0],h.clock[0]);h.receive([.1,-.05]+[0.]*5)
    assert h.n.servo_neutral and h.n.servo_xyz_reversal is None
    h.clock[0]+=.01;h.methods['_servo_sample'](h.n)
    h.clock[0]+=.01;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([.02,0,0],[0,0,0],h.clock[0]);h.receive([.1,-.05]+[0.]*5)
    assert not h.n.servo_neutral and not h.halted
    assert h.n.servo_diagnostics['filtered_velocity'][0]>0


@pytest.mark.parametrize('method',['_servo_watchdog','_servo_sample','_servo_trajectory'])
def test_stale_xyz_intent_stops_with_fresh_lease_and_packets(monkeypatch,method):
    h=harness(monkeypatch);run_motion(h,40)
    h.clock[0]+=.16;h.n.servo_lease_at=h.n.servo_packet_at=h.clock[0]
    count=len(h.sent)
    if method=='_servo_trajectory':h.receive([.1]+[0.]*6)
    else:h.methods[method](h.n)
    assert h.halted and 'XYZ 输入方向已过期' in h.halted[-1]
    assert len(h.sent)==count


def test_intent_observer_cannot_enable_or_renew_a_session(monkeypatch):
    h=harness(monkeypatch);h.n.servo_active=False
    h.methods['_servo_cartesian_command'](h.n,None)
    assert h.n.servo_lease_at==0 and not h.sent and not h.n.servo_active


def test_raw_limits_are_checked_before_xyz_smoothing(monkeypatch):
    h=harness(monkeypatch);h.clock[0]=.02
    h.n.servo_cartesian_intent.update([.02,0,0],[0,0,0],.02)
    h.receive([2.]+[0.]*6)
    assert h.halted and '速度' in h.halted[-1] and not h.sent


def test_xyz_reversal_holds_late_old_direction_frames(monkeypatch):
    h=harness(monkeypatch);run_motion(h,40)
    for _ in range(2):
        h.clock[0]+=.02;h.n.servo_lease_at=h.clock[0]
        h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0])
        h.receive([.1,-.05]+[0.]*5)  # old Servo direction after operator reversal
        assert h.n.servo_neutral and h.n.servo_xyz_reversal is not None
        assert h.n.servo_velocity_filter.second==[0.]*7
    h.clock[0]+=.01;h.methods['_servo_sample'](h.n);anchor=h.sent[-1][0]
    h.clock[0]+=.01;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0]);h.receive([-.1,.05]+[0.]*5)
    assert h.n.servo_xyz_reversal is None and not h.n.servo_neutral
    assert h.n.servo_diagnostics['last_segment_target_q'][0]<anchor


@pytest.mark.parametrize('method',['_servo_watchdog','_servo_sample','_servo_trajectory'])
def test_xyz_reversal_timeout_never_releases_old_motion(monkeypatch,method):
    h=harness(monkeypatch);run_motion(h,40)
    h.clock[0]+=.02;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0]);h.receive([.1,-.05]+[0.]*5)
    h.clock[0]+=.16;h.n.servo_lease_at=h.n.servo_packet_at=h.clock[0]
    h.n.servo_cartesian_intent.update([-.02,0,0],[0,0,0],h.clock[0]);count=len(h.sent)
    if method=='_servo_trajectory':h.receive([.1,-.05]+[0.]*5)
    else:h.methods[method](h.n)
    assert h.halted and 'XYZ 换向输出尚未确认' in h.halted[-1]
    assert len(h.sent)==count
