"""Approved speed policy, without constructing any robot or motor object."""
from source_layout import source_file, implementation_sources
import ast
from pathlib import Path
from unittest.mock import Mock

import pytest

from valve_detector import speed_limits as policy
from valve_detector.mode import ModeSpeedError

ROOT = Path(__file__).resolve().parents[5]
LIMITS = ROOT / 'deploy/config/limits.yaml'


@pytest.fixture
def limits(monkeypatch):
    result = policy.load_limits(LIMITS)
    monkeypatch.setattr(policy, 'installed_limits_path', lambda: LIMITS)
    return result


@pytest.mark.parametrize('text,expected', [
    ('mode: production', 100), ('mode: debug', 100),
    ('mode: debug\ndebug: {speed_percent: 100}', 100),
    ('mode: debug\ndebug: {speed_percent: 10}', 10),
])
def test_driver_modes(tmp_path, text, expected, limits):
    mode = tmp_path / 'mode.yaml'
    mode.write_text(text)
    mode.chmod(0o600)
    assert policy.driver_speed(mode_path=mode, environ={}) == expected


@pytest.mark.parametrize('value', ['101', 'false', '.nan', '.inf', '-1', '0', 'null', '"100"'])
def test_driver_invalid_explicit_speed_refuses(tmp_path, value, limits):
    mode = tmp_path / 'mode.yaml'
    mode.write_text('mode: debug\ndebug: {speed_percent: ' + value + '}')
    mode.chmod(0o600)
    with pytest.raises(ModeSpeedError):
        policy.driver_speed(mode_path=mode, environ={})


@pytest.mark.parametrize('kind', ['linear', 'angular', 'joint', 'playback'])
def test_web_boundary(kind, limits):
    assert policy.web_speed(10, kind) == 10
    assert policy.web_speed('9.5', kind) == 9.5
    for value in (10.001, 100, 0, -1, True, float('nan'), float('inf'), None, [], 10**1000):
        with pytest.raises(ValueError):
            policy.web_speed(value, kind)


@pytest.mark.parametrize('cmd', ['jog_start', 'jog_heartbeat', 'joint_start', 'preview',
                                 'joint_preview', 'xyz_move', 'xyz_preview',
                                 'saved_pose_move', 'workflow_plan'])
def test_forged_requests_rejected_before_hardware(cmd, limits):
    # Extract the real entry point without importing ROS classes or calling init.
    tree = ast.parse(source_file('web_arm').read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'WebArm')
    submit = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'submit')
    ns = {'__package__': 'valve_detector'}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[submit], type_ignores=[])), '<submit>', 'exec'), ns)
    robot = Mock()
    with pytest.raises(ValueError, match='exceeds'):
        ns['submit'](robot, {'cmd': cmd, 'speed_mm_s': 11, 'speed_deg_s': 11})
    assert robot.mock_calls == []


@pytest.mark.parametrize('cmd', ['stop', 'jog_stop', 'disable', 'cancel', 'stop_nav'])
def test_stop_never_reads_limits(cmd, monkeypatch):
    reader = Mock(side_effect=AssertionError('must not read limits'))
    monkeypatch.setattr(policy, 'load_limits', reader)
    policy.validate_web_command({'cmd': cmd, 'speed_mm_s': 999})
    reader.assert_not_called()


def test_no_source_tree_or_hm_fallback(monkeypatch):
    import ament_index_python.packages
    lookup = Mock(return_value='/tmp/test-installed-valve')
    monkeypatch.setattr(ament_index_python.packages, 'get_package_share_directory', lookup)
    assert policy.installed_limits_path() == Path('/tmp/test-installed-valve/config/limits.yaml')
    lookup.assert_called_once_with('agx_studio_common')


def test_missing_limits_rejects_motion(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, 'installed_limits_path', lambda: tmp_path / 'missing')
    with pytest.raises(ValueError, match='installed speed limits'):
        policy.validate_web_command({'cmd': 'jog_start'})


def test_policy_same_in_both_modes(limits):
    assert limits.production == limits.hard_max == 100
    assert limits.linear == limits.angular == limits.joint == limits.playback == 10
    # Generic physical model conversion remains independent of the Web cap.
    from valve_detector.motion_speed import positive_speed
    assert positive_speed(20) == 20


def test_profiles_reject_excess_speed(limits):
    from valve_detector.dog_ops_workflow import validate_profile
    from valve_detector.point_valve_task import validate_valve
    profile = {'name': 'test', 'map_id': 1, 'points': [{'waypoint_id': 1}], 'arm_speed_deg_s': 10}
    assert validate_profile(profile)['arm_speed_deg_s'] == 10
    profile['arm_speed_deg_s'] = 11
    with pytest.raises(ValueError):
        validate_profile(profile)
    # Public valve validator rejects the speed before task execution.
    with pytest.raises(ValueError):
        validate_valve({'enabled': True, 'speed_mm_s': 11})


def test_driver_wait_loop_and_restart_policy():
    expected = '''while :; do
  exit_stamp=$(systemctl show nero-initial-position.service -p ExecMainExitTimestampMonotonic --value)
  if [ "${exit_stamp:-0}" -gt 0 ] && ! systemctl is-active --quiet nero-initial-position.service && ip link show can0 2>/dev/null | grep -q '<[^>]*UP'; then break; fi
  sleep 2
done'''
    driver = (ROOT / 'deploy/boot/run-arm-driver.sh').read_text()
    assert driver[driver.index('while :;'):driver.index('\nspeed_percent=')] == expected
    assert 'auto_enable:=false control_enabled:=false' in driver
    assert 'site-get fw_version' in driver
    for name in ['agx-arm-driver', 'agx-arm-planning', 'agx-arm-servo']:
        assert 'Restart=always' in (ROOT / 'deploy/systemd/user' / (name + '.service')).read_text()
    assert 'Restart=on-failure' in (ROOT / 'deploy/systemd/user/hm-motor.service').read_text()


@pytest.mark.parametrize('mode_name', ['production', 'debug'])
def test_repository_mode_template_inherits_approved_speed(tmp_path, mode_name, limits):
    """Switching the supplied template must not invent an explicit null speed."""
    import yaml
    data = yaml.safe_load((ROOT / 'deploy/config/mode.yaml.example').read_text())
    data['mode'] = mode_name
    assert 'speed_percent' not in data['debug']
    mode = tmp_path / 'mode.yaml'
    mode.write_text(yaml.safe_dump(data))
    mode.chmod(0o600)
    assert policy.driver_speed(mode_path=mode, environ={}) == limits.production
