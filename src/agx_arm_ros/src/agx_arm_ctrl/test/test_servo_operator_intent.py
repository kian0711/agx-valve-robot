import math
import pytest
from agx_arm_ctrl.servo_operator_intent import CartesianCommandIntent
from agx_arm_ctrl.servo_reversal_filter import ServoVelocityFilter
from test_servo_cartesian_intent import harness


def test_rpy_pose_drift_and_throttle_do_not_look_like_operator_reversal():
    intent=CartesianCommandIntent()
    for i in range(100):
        a=i*.001;intent.update([0,0,0],[.1*math.cos(a),.1*math.sin(a),0],1+i*.02)
        assert intent.revision==1
    intent.update([0,0,0],[-.1,0,0],3.01)
    assert intent.revision==2
    intent.update([0,0,0],[0,0,0],3.03)
    assert intent.snapshot(3.03)==((0,0,0),3)
    with pytest.raises(ValueError):intent.snapshot(3.2)


def test_rpy_corrections_are_smooth_but_neutral_and_stale_still_hold(monkeypatch):
    h=harness(monkeypatch)
    h.n.servo_cartesian_intent=CartesianCommandIntent()
    h.n.servo_velocity_filter=ServoVelocityFilter(7)
    for i in range(1,81):
        h.clock[0]=i*.01;h.n.servo_lease_at=h.clock[0]
        if i%2==0:
            h.n.servo_cartesian_intent.update([0,0,0],[0,.1,0],h.clock[0])
            rate=-.05 if i%20 in (0,2) else .1
            h.receive([rate,-rate*.5]+[0.]*5)
        if i>2:h.methods['_servo_sample'](h.n)
        h.actual[:]=[a+(b-a)*.15 for a,b in zip(h.actual,h.command)]
        assert not h.halted
    assert h.n.servo_velocity_filter.reversals==0
    assert h.n.servo_diagnostics.get('neutral_sdk_frames',0)==0
    h.clock[0]+=.02;h.n.servo_lease_at=h.clock[0]
    h.n.servo_cartesian_intent.update([0,0,0],[0,0,0],h.clock[0]);h.receive([.1,-.05]+[0.]*5)
    assert h.n.servo_neutral and h.n.servo_hold_zero
    h.clock[0]+=.16;h.n.servo_lease_at=h.n.servo_packet_at=h.clock[0]
    h.methods['_servo_watchdog'](h.n)
    assert h.halted
