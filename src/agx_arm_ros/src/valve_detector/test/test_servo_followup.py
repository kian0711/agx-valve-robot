import math
import pytest
from valve_detector.continuous_speed import position_velocity_hint,directional_scale
from agx_arm_ctrl.servo_guard import intersect_position_limits,validate_servo_setpoint

def test_recorded_outward_target_is_slowed():
 actual={'joint4':2.1326178130118714}
 hint=position_velocity_hint(['joint4'],[2.140584698762774],actual,.02)
 assert hint['joint4']>0
 assert 0<directional_scale(actual,hint,{'joint4':(-1.01,2.14)})<.4

@pytest.mark.parametrize('positions,horizon',[([], .02),([float('nan')],.02),([0.],0.),([0.],float('inf'))])
def test_malformed_target_is_rejected(positions,horizon):
 with pytest.raises(ValueError):position_velocity_hint(['joint4'],positions,{'joint4':0.},horizon)

def test_driver_rejects_target_outside_stricter_model_bounds():
 hardware={'joint4':(-1.012291,2.146755)};model={'joint4':(-1.01,2.14)}
 limits=intersect_position_limits(hardware,model)
 target=[2.140584698762774];actual={'joint4':2.1326178130118714}
 validate_servo_setpoint(['joint4'],target,[0.],actual,hardware)
 with pytest.raises(ValueError):validate_servo_setpoint(['joint4'],target,[0.],actual,limits)
 assert limits['joint4'][0]>=hardware['joint4'][0] and limits['joint4'][1]<=model['joint4'][1]

@pytest.mark.parametrize('hardware,model', [({'j':(-1,1)},{'k':(-1,1)}),({'j':(0,1)},{'j':(2,3)}),({'j':(-1,float('nan'))},{'j':(-1,1)})])
def test_bad_limit_configuration_is_rejected(hardware,model):
 with pytest.raises(ValueError):intersect_position_limits(hardware,model)
