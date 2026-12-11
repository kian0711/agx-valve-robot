"""Replay position-limit approach without ROS, CAN or robot motion."""
import math
import pytest
from agx_arm_ctrl.servo_position_envelope import limit_approach_velocity
from agx_arm_ctrl.servo_guard import validate_servo_setpoint


def rates(v, reference, actual, limits=None, **kw):
    return limit_approach_velocity(
        list(reference), v, reference, actual, limits or dict.fromkeys(reference, (-1., 1.)), .02, **kw)


def test_center_does_not_reduce_requested_rate():
    assert rates([.4, -.2], {'a': 0., 'b': 0.}, {'a': 0., 'b': 0.}) == ([.4, -.2], 1.)


def test_commanded_lead_slows_before_measured_position_reaches_boundary():
    values, scale = rates([.4, -.2], {'a': .99, 'b': 0.}, {'a': .96, 'b': 0.})
    assert 0 < scale < .11
    assert values == pytest.approx([.4*scale, -.2*scale])


@pytest.mark.parametrize('sign', [-1, 1])
def test_approach_stays_inside_and_reverse_can_leave(sign):
    reference = {'a': sign*.94}
    measured = dict(reference)
    previous_scale = 1.
    for _ in range(500):
        v, scale = rates([sign*.4], reference, measured)
        assert scale <= previous_scale+1e-12
        reference['a'] += v[0]*.02
        measured['a'] += (reference['a']-measured['a'])*.4
        assert abs(reference['a']) <= .998+1e-12
        previous_scale = scale
    v, scale = rates([-sign*.4], reference, measured)
    assert scale == 1. and sign*v[0] < 0


def test_measured_position_ahead_of_command_also_limits_rate():
    v, scale = rates([.4], {'a': .95}, {'a': .999})
    assert v == [0.] and scale == 0.


@pytest.mark.parametrize('bad', [1.01, float('nan'), float('inf')])
def test_invalid_reference_or_feedback_is_not_clamped(bad):
    with pytest.raises(ValueError): rates([.1], {'a': bad}, {'a': 0.})
    with pytest.raises(ValueError): rates([.1], {'a': 0.}, {'a': bad})


def test_raw_servo_limit_rejection_keeps_joint_and_bounds():
    with pytest.raises(ValueError, match='Servo 输出超出关节限位：joint3'):
        validate_servo_setpoint(['joint3'], [1.01], [.1],
                                {'joint3': .99}, {'joint3': (-1., 1.)})


def test_malformed_dimensions_and_limits_fail_closed():
    with pytest.raises(ValueError):
        rates([.1, .1], {'a': 0.}, {'a': 0.})
    with pytest.raises(ValueError):
        rates([float('nan')], {'a': 0.}, {'a': 0.})
    with pytest.raises(ValueError):
        rates([.1], {'a': 0.}, {'a': 0.}, {'a': (1., -1.)})
