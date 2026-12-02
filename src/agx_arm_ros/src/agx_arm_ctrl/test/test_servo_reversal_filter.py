import math
import pytest
from agx_arm_ctrl.servo_reversal_filter import ServoVelocityFilter


def settled():
    f = ServoVelocityFilter(3)
    for _ in range(150): f.update([.05,-.1,.025],.02)
    return f


def test_isolated_reversal_keeps_continuous_direction():
    f = settled()
    for _ in range(20):
        out = f.update([-.04,.08,-.02],.02)
        assert out[0]>0 and out[1]<0 and f.reversals==0
        for _ in range(8): f.update([.05,-.1,.025],.02)
    assert f.suppressed_reversals==20


def test_persistent_reversal_brakes_on_second_sample():
    f=settled()
    f.update([-.05,.1,-.025],.02)
    assert f.reversals==0
    out=f.update([-.05,.1,-.025],.02)
    assert f.reversals==1 and out[0]<0 and out[1]>0


def test_large_impulse_cannot_emit_unconfirmed_reverse():
    f=settled()
    assert f.update([-100.,200.,-50.],.02)==[0.]*3
    assert f.reversals==1


def test_zero_frame_clears_pending_and_has_no_tail():
    f=settled();f.update([-.05,.1,-.025],.02)
    assert f.update([0.]*3,.02)==[0.]*3
    assert f.reversal_candidate is None and f.first==f.second==[0.]*3


@pytest.mark.parametrize('v,dt',[([math.nan,0,0],.02),([.1],.02),([0,0,0],0),([0,0,0],.21)])
def test_invalid_input_never_mutates_filter(v,dt):
    f=settled();before=(f.first[:],f.second[:],f.reversals,f.reversal_candidate)
    with pytest.raises(ValueError):f.update(v,dt)
    assert before==(f.first,f.second,f.reversals,f.reversal_candidate)
