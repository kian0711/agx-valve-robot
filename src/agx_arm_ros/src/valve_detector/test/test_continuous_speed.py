import math
import pytest
from valve_detector.continuous_speed import directional_scale,ramp_speed

@pytest.mark.parametrize('q,v,expected',[(0.,.1,1.),(.99,-.1,1.),(.999,.1,0.),(-.999,-.1,0.),(-.99,.1,1.)])
def test_directional_limit_scale(q,v,expected):
 assert directional_scale({'j':q},{'j':v},{'j':(-1.,1.)})==expected

def test_near_limit_slowdown_is_continuous():
 values=[directional_scale({'j':q},{'j':.1},{'j':(-1.,1.)}) for q in [.98,.985,.99,.995,.998]]
 assert values[0]==1. and values[-1]<1e-12
 assert all(a>=b for a,b in zip(values,values[1:]))

def test_ramp_does_not_jump_or_overshoot():
 current=0.;values=[]
 for _ in range(20):
  current=ramp_speed(current,.02,.1,.02);values.append(current)
 assert abs(values[0]-.002)<1e-12 and values[-1]==.02
 assert all(0<=b-a<=.00200000001 for a,b in zip(values,values[1:]))
 assert abs(ramp_speed(.02,.005,.1,.02)-.018)<1e-12

@pytest.mark.parametrize('q',[1.001,float('nan'),float('inf')])
def test_real_bounds_and_nonfinite_feedback_rejected(q):
 with pytest.raises(ValueError):directional_scale({'j':q},{'j':.1},{'j':(-1.,1.)})
