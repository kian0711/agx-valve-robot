"""Exercise real joystick admission without creating hardware or sending motion."""
import queue
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from agx_arm_bridge import arm_commands
from agx_studio_common import speed_limits


def request(command, space):
    return dict(cmd=command, client='offline-test', seq=1, release_protocol=3,
                joystick_space=space, joystick_axes=[0.1, 0., 0.],
                joystick_frame=1, speed_mm_s=60., speed_deg_s=3.)


@pytest.fixture
def arm(monkeypatch):
    # Only policy I/O and the physical boot gate are isolated. Both production
    # speed validation and joystick vector validation execute unchanged.
    monkeypatch.setattr(speed_limits, 'load_limits', Mock())
    monkeypatch.setattr(arm_commands, 'require_boot_home', Mock())
    return SimpleNamespace(effector_type='none', saved_pose_active=False,
        xyz_active=False, busy=False, hold_active=False, workflow_owner=None,
        recovery_active=False, stop_verifying=False, inbox=queue.Queue(),
        assert_limits_ready=Mock(), cancel_sequence=Mock())


@pytest.mark.parametrize('command', ['jog_start', 'jog_heartbeat'])
@pytest.mark.parametrize('space', ['xyz', 'rpy'])
def test_sixty_mm_setting_reaches_command_queue(arm, command, space):
    data = request(command, space)
    arm_commands.submit_command(arm, data)
    assert arm.inbox.get_nowait() == data


@pytest.mark.parametrize('command', ['jog_start', 'jog_heartbeat'])
@pytest.mark.parametrize('key,value', [
    ('speed_mm_s', 60.001), ('speed_mm_s', 0.), ('speed_mm_s', -1.),
    ('speed_mm_s', float('nan')), ('speed_mm_s', float('inf')),
    ('speed_mm_s', True), ('speed_mm_s', '60'),
    ('speed_deg_s', 20.001), ('speed_deg_s', float('nan')),
])
def test_invalid_or_excessive_speed_never_enqueues(arm, command, key, value):
    data = request(command, 'xyz')
    data[key] = value
    with pytest.raises(ValueError):
        arm_commands.submit_command(arm, data)
    assert arm.inbox.empty()


def test_sixty_mm_does_not_bypass_stop_confirmation(arm):
    arm.stop_verifying = True
    with pytest.raises(ValueError, match='停止尚未确认'):
        arm_commands.submit_command(arm, request('jog_start', 'xyz'))
    assert arm.inbox.empty()


def test_sixty_mm_does_not_bypass_joint_readiness(arm):
    arm.assert_limits_ready.side_effect = ValueError('fixture joint limit')
    with pytest.raises(ValueError, match='fixture joint limit'):
        arm_commands.submit_command(arm, request('jog_start', 'xyz'))
    assert arm.inbox.empty()


def test_stop_remains_available_with_invalid_stale_speed(arm):
    arm.stop_verifying = True
    data = request('jog_stop', 'xyz')
    data['speed_mm_s'] = float('inf')
    arm_commands.submit_command(arm, data)
    assert arm.inbox.get_nowait() == data
    arm.cancel_sequence.assert_called_once_with('offline-test', 1)
