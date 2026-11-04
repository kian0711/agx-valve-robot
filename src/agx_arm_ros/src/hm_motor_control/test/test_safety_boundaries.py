"""Exact feedback, thermal, ownership and confirmation boundaries without CAN."""
from unittest.mock import patch
import pytest
from hm_motor_control.controller import MotorController
from hm_motor_control.protocol import special


class FakeBus:
    def __init__(self, *args):
        self.sent = []

    def send(self, can_id, data):
        self.sent.append((can_id, data))

    def close(self):
        pass


@pytest.fixture
def controller():
    with patch('hm_motor_control.controller.threading.Thread.start'):
        node = MotorController(FakeBus)
    node.link_state = lambda: dict(up=True, bitrate=1000000)
    node.action(dict(cmd='connect'))
    node.registers = dict(p_max=12.5, v_max=30., t_max=10., can_id=1, can_master=0)
    node.ingest(0, bytes.fromhex('0180008008002021'))
    yield node
    node.alive = False
    node.bus.close()


@pytest.mark.parametrize('age,accepted', [(0.8, True), (0.800001, False)])
def test_feedback_age_boundary(controller, age, accepted):
    controller.feedback_at = 0.
    with patch('hm_motor_control.controller.time.monotonic', return_value=age):
        if accepted:
            assert controller._fresh() is controller.feedback
        else:
            with pytest.raises(ValueError, match='反馈过期'):
                controller._fresh()
    assert controller.bus.sent == []


@pytest.mark.parametrize('sensor', ['mos_temperature_c', 'rotor_temperature_c'])
@pytest.mark.parametrize('temperature,accepted', [(79.999, True), (80., False)])
def test_thermal_boundary(controller, sensor, temperature, accepted):
    controller.feedback[sensor] = temperature
    if accepted:
        assert controller._fresh() is controller.feedback
    else:
        with pytest.raises(ValueError):
            controller._fresh()
    assert controller.bus.sent == []


def test_other_client_cannot_renew_or_take_control(controller):
    controller.action(dict(cmd='enable', client='owner', site_safe=True))
    before = list(controller.bus.sent)
    stamp = controller.heartbeat_at
    controller.action(dict(cmd='heartbeat', client='other'))
    assert controller.heartbeat_at == stamp
    with pytest.raises(ValueError):
        controller.action(dict(cmd='enable', client='other', site_safe=True))
    assert controller.bus.sent == before
    with patch('hm_motor_control.controller.time.monotonic', return_value=stamp + 0.1):
        controller.action(dict(cmd='heartbeat', client='owner'))
    assert controller.heartbeat_at == stamp + 0.1


@pytest.mark.parametrize('cmd,code', [('zero', 0xFE), ('clear_error', 0xFB)])
@pytest.mark.parametrize('confirmed', [None, False, 1, 'true', True])
def test_dangerous_maintenance_requires_boolean_confirmation(controller, cmd, code, confirmed):
    if confirmed is True:
        controller.action(dict(cmd=cmd, confirmed=confirmed))
        assert controller.bus.sent == [(1, special(code))]
    else:
        with pytest.raises(ValueError):
            controller.action(dict(cmd=cmd, confirmed=confirmed))
        assert controller.bus.sent == []
