"""Exercise startup logging without constructing any motor or HTTP server."""
from unittest.mock import Mock

import pytest
from rclpy.logging import LoggingSeverity
from agx_studio_common.mode import load_mode
from hm_motor_control import node


@pytest.mark.parametrize('mode, configured, level', [('production', 'debug', 'INFO'),
    ('debug', 'debug', 'DEBUG'), ('debug', 'warning', 'WARN'),
    ('debug', 'error', 'ERROR'), ('debug', 'fatal', 'FATAL')])
def test_logging_only_integration(tmp_path, monkeypatch, mode, configured, level):
    path = tmp_path / 'mode.yaml'
    path.write_text('mode: ' + mode + '\ndebug: {log_level: ' + configured + '}')
    path.chmod(0o600)
    logger = Mock()
    reader = Mock(side_effect=lambda **kwargs: load_mode(path, environ={}, **kwargs))
    motor = Mock(side_effect=AssertionError('must not construct real motor'))
    server = Mock(side_effect=AssertionError('must not bind a port'))
    monkeypatch.setattr(node, 'load_mode', reader)
    monkeypatch.setattr(node, 'MotorController', motor)
    monkeypatch.setattr(node, 'ThreadingHTTPServer', server)
    node.configure_mode_logging(logger)
    reader.assert_called_once_with(logger=logger)
    logger.set_level.assert_called_once_with(getattr(LoggingSeverity, level))
    motor.assert_not_called()
    server.assert_not_called()
    if mode == 'debug':
        assert 'AGX STUDIO RUNNING IN DEBUG MODE' in logger.warning.call_args[0][0]
    else:
        logger.info.assert_called_once_with('mode=production')


@pytest.mark.parametrize('failure', ['unapproved', 'excess', 'unexpected', 'missing_reader'])
def test_logging_failure_uses_info_without_motor(tmp_path, monkeypatch, failure):
    path = tmp_path / 'mode.yaml'
    path.write_text('mode: debug\ndebug: {speed_percent: 31}')
    path.chmod(0o600)
    limits = tmp_path / 'limits.yaml'
    if failure == 'excess':
        limits.write_text('speed_percent_hard_max: 30')
    reader = Mock(side_effect=lambda **kwargs: load_mode(
        path, environ={}, limits_path=limits, **kwargs))
    if failure == 'unexpected':
        reader.side_effect = RuntimeError('sensitive configuration contents')
    if failure == 'missing_reader':
        reader = None
    logger = Mock()
    motor = Mock(side_effect=AssertionError('must not construct motor'))
    monkeypatch.setattr(node, 'load_mode', reader)
    monkeypatch.setattr(node, 'MotorController', motor)
    node.configure_mode_logging(logger)
    logger.set_level.assert_called_once_with(LoggingSeverity.INFO)
    logger.error.assert_any_call('mode logging failed; using mode=production log_level=info')
    assert 'sensitive' not in str(logger.mock_calls)
    motor.assert_not_called()


def test_import_error_does_not_prevent_hm_module_loading(monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path
    monkeypatch.setitem(sys.modules, 'agx_studio_common.mode', None)
    spec = importlib.util.spec_from_file_location(
        'hm_motor_control._mode_import_fallback_test', Path(node.__file__))
    isolated = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(isolated)
    assert isolated.load_mode is None
    logger = Mock()
    motor = Mock(side_effect=AssertionError('must not construct motor'))
    monkeypatch.setattr(isolated, 'MotorController', motor)
    isolated.configure_mode_logging(logger)
    logger.set_level.assert_called_once_with(LoggingSeverity.INFO)
    logger.error.assert_called_once()
    motor.assert_not_called()
