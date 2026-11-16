"""Synthetic lagging/stalled plants; these tests never construct a robot node."""
import ast
import math
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as S

import pytest

from agx_arm_ctrl.servo_guard import (
    CONTINUOUS_FEEDBACK_LEASH_RAD, anchored_servo_stream_target,
    validate_servo_stream_setpoint,
)
from agx_arm_ctrl.servo_tracking import ServoTrackingGovernor
from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter
from agx_arm_ctrl.rolling_segment import RollingSegment


def test_zero_lag_preserves_requested_rate_and_joint_ratio():
    g=ServoTrackingGovernor(3,.04)
    assert g.update([.1,-.2,.3],[0.,0.,0.],[0.,0.,0.],1.,.02)==[.1,-.2,.3]
    result=g.update([.1,-.2,.3],[.015,0.,0.],[0.,0.,0.],1.02,.02)
    assert result==pytest.approx([.05,-.1,.15])
    assert g.scale==pytest.approx(.5)
    # Reversing toward measured position must not be blocked by forward lead.
    assert g.update([-.1,.2,-.3],[.015,0.,0.],[0.,0.,0.],1.04,.02)==[-.1,.2,-.3]


@pytest.mark.parametrize('case',['nan','dimension','clock','dt','hard_leash'])
def test_invalid_feedback_never_mutates_governor(case):
    g=ServoTrackingGovernor(1,.04);g.update([.1],[0.],[0.],1.,.02)
    before=(g.progress[:],g.last_at,g.scale,g.lead)
    args=dict(velocities=[.1],reference=[0.],actual=[0.],now=1.02,dt=.02)
    if case=='nan':args['actual']=[float('nan')]
    if case=='dimension':args['velocities']=[]
    if case=='clock':args['now']=1.
    if case=='dt':args['dt']=.201
    if case=='hard_leash':args['reference']=[.041]
    with pytest.raises(ValueError):g.update(**args)
    assert (g.progress,g.last_at,g.scale,g.lead)==before


def test_stuck_joint_is_stopped_even_if_other_joints_move():
    g=ServoTrackingGovernor(2,.04)
    for i in range(26):
        g.update([.2,.1],[.015,i*.001],[0.,i*.001],1.+i*.02,.02)
        if i==24:break
    with pytest.raises(ValueError,match='无进展'):
        g.update([.2,.1],[.015,.03],[0.,.03],1.51,.02)


def methods(clock):
    path=Path(__file__).resolve().parents[1]/'agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree=ast.parse(path.read_text())
    fns=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in ('_servo_trajectory','_servo_sample')]
    scope=dict(time=S(monotonic=lambda:clock[0]),RollingSegment=RollingSegment,
               validate_servo_stream_setpoint=validate_servo_stream_setpoint,
               anchored_servo_stream_target=anchored_servo_stream_target,
               CONTINUOUS_FEEDBACK_LEASH_RAD=CONTINUOUS_FEEDBACK_LEASH_RAD)
    exec(compile(ast.Module(body=fns,type_ignores=[]),str(path),'exec'),scope)
    return scope['_servo_trajectory'],scope['_servo_sample']


@pytest.mark.parametrize('blocked',[False,True])
def test_real_driver_callbacks_with_slow_or_blocked_feedback(monkeypatch,blocked):
    trace=ModuleType('agx_studio_common.stop_trace');trace.stamp_target=lambda *args,**kwargs:None
    monkeypatch.setitem(sys.modules,'agx_studio_common.stop_trace',trace)
    actual=[0.]*7;command=[0.]*7;clock=[0.];sent=[];halted=[]
    names=[f'joint{i}' for i in range(1,8)]
    n=S(servo_active=True,drag_teach_active=False,servo_lease_at=0.,servo_packet_at=0.,
        servo_sample_at=0.,arm_joint_names=names,arm_limits=dict.fromkeys(names,(-3.,3.)),
        arm_velocity_limits=dict.fromkeys(names,1.),servo_diagnostics={'start_q':[0.]*7},
        servo_velocity_filter=ServoVelocityFilter(7),servo_segment=None)
    def halt(reason):halted.append(reason);n.servo_active=False;n.servo_segment=None
    def send(q):command[:]=q;sent.append(q)
    n._halt_servo=halt
    n.agx_arm=S(get_joint_angles=lambda:S(hz=100,msg=actual[:]),
                get_arm_status=lambda:S(hz=100,msg=S(arm_status=0)),move_j=send)
    receive,tick=methods(clock)
    rates=[.1,-.2,.25,-.05,.15,0.,.05];scales=[]
    for step in range(1,1001):
        clock[0]=step*.01;n.servo_lease_at=clock[0]
        tick(n)
        if step%2==0:
            point=S(positions=[q+v*.02 for q,v in zip(actual,rates)],velocities=rates,
                    time_from_start=S(sec=0,nanosec=20000000))
            receive(n,S(joint_names=names,points=[point],header=S(stamp=S(sec=0,nanosec=0))))
        if halted:break
        if not blocked:
            # Slow first-order plant, with 250 ms measured response time.
            actual[:]=[q+(target-q)*(-math.expm1(-.01/.25)) for q,target in zip(actual,command)]
        if n.servo_diagnostics.get('tracking_speed_scale') is not None:
            scales.append(n.servo_diagnostics['tracking_speed_scale'])
        assert max(abs(c-a) for c,a in zip(command,actual))<CONTINUOUS_FEEDBACK_LEASH_RAD
    if blocked:
        assert halted and '无进展' in halted[-1]
        assert clock[0]<1.
        count=len(sent);clock[0]+=.01;tick(n);assert len(sent)==count
    else:
        assert not halted
        assert len(sent)>=990 and actual[2]>.25
        assert min(scales)<.8 and min(scales[-100:])>.01
        assert n.servo_diagnostics['tracking_lead_rad']<=.020001
