"""Mode policy tests use private temporary files, never robot configuration."""
from dataclasses import FrozenInstanceError
import logging
from pathlib import Path
from unittest.mock import patch, Mock

import pytest
import yaml

from valve_detector.mode import Mode, ModeSpeedError, load_mode, main


def config(tmp_path, text='mode: production\n', permissions=0o600):
    path = tmp_path / 'mode.yaml'
    path.write_text(text)
    path.chmod(permissions)
    return path


def test_missing_file(tmp_path, caplog):
    with caplog.at_level(logging.INFO):
        result = load_mode(tmp_path / 'missing', environ={})
    assert result == Mode()
    assert 'using production' in caplog.text
    assert 'mode=production' in caplog.text


@pytest.mark.parametrize('text', [
    'mode: production\nmode: debug', '', 'mode: nonsense', 'mode: [debug]', '[]', 'mode: [',
    'mode: debug\ndebug: []', 'mode: debug\ndebug: {auth: false}',
    'mode: debug\ndebug: {log_level: invalid}',
    'mode: debug\ndebug: {diagnostics_api: yesPlease}',
    'mode: debug\ndebug: {allowed_origins: ["*"]}',
    'mode: debug\ndebug: {allowed_origins: ["http://user:secret@localhost"]}',
    'mode: debug\ndebug: {allowed_origins: ["http://localhost/path"]}',
    'mode: debug\ndebug: {allowed_origins: ["http://localhost:999999"]}',
    'mode: debug\ndebug: {allowed_origins: null}',
    'mode: debug\ndebug: {bind_address: invalid}',
    'mode: debug\ndebug: {speed_percent: false}',
    'mode: debug\ndebug: {speed_percent: .nan}',
    'mode: debug\ndebug: {speed_percent: -1}',
    'mode: debug\nspeed_percent_hard_max: 9999',
])
def test_invalid_falls_closed(tmp_path, caplog, text):
    result = load_mode(config(tmp_path, text), environ={})
    assert result == Mode()
    assert 'using production' in caplog.text
    assert 'secret' not in caplog.text


@pytest.mark.parametrize('permissions', [0o644, 0o666, 0o400, 0o700])
def test_permissions_fail_closed(tmp_path, permissions):
    assert load_mode(config(tmp_path, 'mode: debug', permissions), environ={}) == Mode()


def test_owner_and_symlink_fail_closed(tmp_path):
    path = config(tmp_path, 'mode: debug')
    with patch('valve_detector.mode.os.getuid', return_value=-1):
        assert load_mode(path, environ={}) == Mode()
    link = tmp_path / 'link'
    link.symlink_to(path)
    assert load_mode(link, environ={}) == Mode()
    assert load_mode(tmp_path, environ={}) == Mode()


@pytest.mark.parametrize('file_mode, env_mode, expected', [
    ('production', 'debug', 'production'), ('debug', 'production', 'production'),
    ('debug', 'debug', 'debug'), ('debug', 'nonsense', 'production'),
])
def test_env_never_elevates(tmp_path, file_mode, env_mode, expected):
    assert load_mode(config(tmp_path, 'mode: ' + file_mode),
                     environ={'AGX_MODE': env_mode}).mode == expected


def test_debug_warning_differences_and_snapshot(tmp_path, caplog):
    path = config(tmp_path, '''mode: debug
debug:
  bind_address: 0.0.0.0
  allowed_origins: ["http://192.168.10.45:8082"]
  log_level: error
  diagnostics_api: true
''')
    result = load_mode(path, environ={})
    assert result.mode == 'debug'
    assert result.authentication_required is True
    assert result.speed_percent is None
    assert 'AGX STUDIO RUNNING IN DEBUG MODE' in caplog.text
    assert set(result.differences()) == {'mode', 'bind_address', 'allowed_origins',
                                         'log_level', 'diagnostics_api'}
    path.write_text('mode: production')
    assert result.mode == 'debug'  # no implicit hot reload
    with pytest.raises(FrozenInstanceError):
        result.mode = 'production'
    assert Mode().differences() == {}


def test_production_ignores_debug_and_forced_downgrade(tmp_path, caplog):
    path = config(tmp_path, 'mode: production\ndebug: {speed_percent: 99999}')
    assert load_mode(path, environ={}) == Mode()
    assert 'ignores debug' in caplog.text
    path.write_text('mode: debug\ndebug: {speed_percent: 99999}')
    assert load_mode(path, environ={'AGX_MODE': 'production'}) == Mode()


@pytest.mark.parametrize('enabled, authenticated, expected', [
    (False, False, 404), (False, True, 404),
    (True, False, 401), (True, True, 200),
])
def test_future_diagnostics_policy(tmp_path, enabled, authenticated, expected):
    text = 'mode: debug\ndebug: {diagnostics_api: true}' if enabled else 'mode: production'
    result = load_mode(config(tmp_path, text), environ={})
    assert result.diagnostics_status(authenticated) == expected


def test_speed_ceiling_from_repository_only(tmp_path):
    path = config(tmp_path, 'mode: debug\ndebug: {speed_percent: 31}')
    limits = tmp_path / 'repository-limits.yaml'
    limits.write_text('speed_percent_hard_max: 30')  # fixture, not a robot setting
    with pytest.raises(ModeSpeedError, match='exceeds'):
        load_mode(path, environ={}, limits_path=limits)
    path.write_text('mode: debug\ndebug: {speed_percent: 30}')
    assert load_mode(path, environ={}, limits_path=limits).speed_percent == 30
    assert 'speed_percent' in load_mode(path, environ={}, limits_path=limits).differences()


@pytest.mark.parametrize('limits_text', [None, '[]', 'speed_percent_hard_max: false',
                                         'speed_percent_hard_max: .inf', '{}'])
def test_explicit_speed_requires_approved_limits(tmp_path, limits_text):
    path = config(tmp_path, 'mode: debug\ndebug: {speed_percent: 1}')
    limits = tmp_path / 'limits.yaml'
    if limits_text is not None:
        limits.write_text(limits_text)
    with pytest.raises(ModeSpeedError, match='requires approved'):
        load_mode(path, environ={}, limits_path=limits)


def test_cli_missing_outputs_only_production(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('AGX_MODE', raising=False)
    assert main(['get']) == 0
    assert capsys.readouterr().out == 'production\n'
    assert not (tmp_path / '.config').exists()


def test_cli_speed_error_is_nonzero(tmp_path, monkeypatch, capsys):
    config(tmp_path, 'mode: debug\ndebug: {speed_percent: 10}')
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.setattr('valve_detector.mode._read_private_yaml',
                        lambda path: {'mode': 'debug', 'debug': {'speed_percent': 10}})
    monkeypatch.setattr('valve_detector.mode._repository_limits_path', lambda: None)
    monkeypatch.delenv('AGX_MODE', raising=False)
    assert main(['get']) == 2
    assert capsys.readouterr().out == ''


def test_repository_template_is_production():
    root = Path(__file__).resolve().parents[5]
    template = root / 'deploy/config/mode.yaml.example'
    assert yaml.safe_load(template.read_text())['mode'] == 'production'



def test_ros_nodes_share_one_process_snapshot(tmp_path, monkeypatch):
    from valve_detector import mode as module
    path = config(tmp_path, 'mode: debug')
    actual = module.load_mode
    reader = Mock(side_effect=lambda **kwargs: actual(path, environ={}, **kwargs))
    monkeypatch.setattr(module, 'load_mode', reader)
    monkeypatch.setattr(module, '_ROS_MODE', None)
    first, second = Mock(), Mock()
    result = module.load_ros_mode(first)
    path.write_text('mode: production')
    assert module.load_ros_mode(second) is result
    assert result.mode == 'debug'
    assert reader.call_count == 1
    assert 'AGX STUDIO RUNNING IN DEBUG MODE' in second.warning.call_args[0][0]
