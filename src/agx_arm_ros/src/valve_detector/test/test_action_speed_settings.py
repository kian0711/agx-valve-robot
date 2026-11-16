"""Independent action speeds and chassis admission, with no hardware commands."""
from html.parser import HTMLParser
import math
import threading

import pytest

from agx_chassis_bridge.chassis_direction import (
    ChassisDirection, DIRECTIONS, MAX_LINEAR_M_S, joystick_velocity, velocity,
)
from agx_task_workflow.dog_ops_workflow import DogOps, validate_profile
from test_dog_ops import FakeBridge


@pytest.mark.parametrize('direction', DIRECTIONS)
def test_manual_chassis_accepts_maximum_translation(direction):
    result = velocity(dict(direction=direction, linear=1.5, angular=1))
    assert math.hypot(result['linear']['x'], result['linear']['y']) <= MAX_LINEAR_M_S == 1.5
    assert abs(result['angular']['z']) <= 1


@pytest.mark.parametrize('value', [1.500001, 2.4, 0, -.1, True, None, [], float('nan'), float('inf'), 10**1000])
def test_chassis_invalid_speed_is_rejected_before_any_session(value):
    arm = ChassisDirection.__new__(ChassisDirection)
    arm.lock = threading.RLock()
    with pytest.raises(ValueError):
        arm.command(dict(client='fixture', seq=1, action='start', direction='forward', linear=value))
    assert not hasattr(arm, 'worker') and not hasattr(arm, 'job')


def test_stop_does_not_validate_obsolete_speed_and_analog_translation_is_capped():
    arm = ChassisDirection.__new__(ChassisDirection)
    arm.lock, arm.cancelled, arm.job = threading.RLock(), {}, None
    arm.snapshot = lambda: {'active': False}
    assert arm.command(dict(action='stop', client='fixture', seq=1, linear=999)) == {'active': False}
    assert joystick_velocity(dict(vx=.3, vy=.4, wz=.5))['linear'] == dict(x=.3, y=.4)
    assert joystick_velocity(dict(vx=.9, vy=1.2, wz=.5))['linear'] == dict(x=.9,y=1.2)
    with pytest.raises(ValueError):
        joystick_velocity(dict(vx=1.1, vy=1.1, wz=.5))


def profile(steps):
    return dict(name='independent speeds', map_id=6, arm_speed_deg_s=9,
                points=[dict(waypoint_id=62, arm=dict(steps=steps))])


@pytest.mark.parametrize('value', [0, -1, True, None, float('nan'), float('inf')])
def test_task_step_rejects_invalid_speed(value):
    with pytest.raises(ValueError):
        validate_profile(profile([dict(pose_id='recognition', delay_s=0, speed_deg_s=value)]))


@pytest.mark.parametrize('explicit', [True, False])
def test_each_task_step_dispatches_its_own_speed_and_old_profiles_keep_defaults(tmp_path, explicit):
    steps = [dict(pose_id='recognition', delay_s=0), dict(pose_id='rotation', delay_s=0)]
    if explicit:
        steps[0]['speed_deg_s'], steps[1]['speed_deg_s'] = 11, 13
    bridge = FakeBridge()
    ops = DogOps(bridge, tmp_path / 'jobs.json')
    saved = ops.profile_put(profile(steps))
    job = ops.create_job(saved['id'])
    ops.jobs[job['id']].update(phase='confirm_arm', point_index=0)
    assert ops.confirm(job['id'], True)['phase'] == 'arm_running'
    first = bridge.calls[-1][1]
    assert first['pose_id'] == 'recognition' and first['speed_deg_s'] == (11 if explicit else 9)
    bridge.arm_status = lambda: dict(execution_ready=True, fault_code=0,
                                     saved_pose=dict(phase='done', active=False))
    ops.poll(job['id'])
    second = bridge.calls[-1][1]
    assert second['pose_id'] == 'rotation' and second['speed_deg_s'] == (13 if explicit else 9)
    restored = DogOps(bridge, tmp_path / 'jobs.json').profile_list()[0]
    assert restored['points'][0]['arm']['steps'] == steps


def test_rendered_presets_keep_one_independent_speed_input_each():
    from agx_studio_web.arm_ui import ARM_HTML
    from agx_chassis_bridge.chassis_direction import DIRECTION_HTML

    class Inputs(HTMLParser):
        def __init__(self):
            super().__init__()
            self.items = []

        def handle_starttag(self, tag, attrs):
            if tag == 'input':
                self.items.append(dict(attrs))

    parser = Inputs()
    parser.feed(ARM_HTML + DIRECTION_HTML)
    for ident in ('recognitionSpeedDeg', 'rotationSpeedDeg', 'initialSpeed',
                  'handleHorizontalSpeed', 'handleVerticalSpeed'):
        assert sum(item.get('id') == ident for item in parser.items) == 1, ident
    for key in ('rotationSpeedDeg', 'handleHorizontalSpeed', 'handleVerticalSpeed'):
        assert "speed:'" + key + "'" in ARM_HTML
    drive = next(item for item in parser.items if item.get('id') == 'chassisDirectionLinear')
    assert float(drive['max']) == MAX_LINEAR_M_S
