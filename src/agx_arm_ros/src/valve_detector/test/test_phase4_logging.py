"""Failure injection uses fake sinks/arm objects and never constructs ROS nodes."""
from source_layout import source_file, implementation_sources
import ast
import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, AsyncMock

import pytest

from valve_detector.mode import Mode, load_ros_mode
from valve_detector.logging_bridge import configure_module_logging, RosLogHandler


@pytest.mark.parametrize('mode,debug_visible', [(Mode(), False),
    (Mode(mode='debug', log_level='debug'), True),
    (Mode(mode='debug', log_level='fatal'), False)])
def test_mode_levels_and_safety_bypass(mode, debug_visible, caplog):
    sink = Mock()
    with caplog.at_level(logging.DEBUG):
        configure_module_logging(mode, sink)
        module = logging.getLogger('valve_detector.test_phase4')
        module.debug('debug-marker')
        logging.getLogger('valve_detector.safety.test_phase4').error('stop-failed-marker')
    assert ('debug-marker' in caplog.text) == debug_visible
    assert 'stop-failed-marker' in caplog.text
    sink.get_child.return_value.set_level.assert_called_with(logging.ERROR)
    sink.get_child.return_value.error.assert_called_with('stop-failed-marker')


def test_bridge_is_not_duplicated_and_sink_failure_does_not_escape(caplog):
    sink = Mock()
    configure_module_logging(Mode(), sink)
    configure_module_logging(Mode(), sink)
    parent = logging.getLogger('valve_detector')
    assert sum(isinstance(h, RosLogHandler) for h in parent.handlers) == 1
    sink.warning.side_effect = RuntimeError('fixture-secret-value')
    logging.getLogger('valve_detector.test_phase4').warning('static-context')
    assert 'ROS logging bridge failed' in caplog.text
    assert 'fixture-secret-value' not in caplog.text


@pytest.mark.parametrize('mode', [Mode(), Mode(mode='debug', log_level='fatal')])
def test_disconnect_stop_failure_always_errors_without_secret(mode, caplog):
    from valve_detector.web_camera_valve import ValveWebNode
    class Socket:
        request = NS(headers={'Authorization': 'Bearer fixture-secret-value'})
        remote_address = ('127.0.0.1', 1)
        send = AsyncMock()
        close = AsyncMock()
        async def __aiter__(self):
            yield json.dumps({'cmd': 'jog_start', 'client': 'test', 'seq': 1})
    fake = NS(security=Mock(), arm=Mock(), chassis_direction=Mock())
    fake.chassis_direction.snapshot.return_value = {'active': False}
    def submit(data):
        if data['cmd'] == 'jog_stop':
            raise RuntimeError('fixture-secret-value')
    fake.arm.submit.side_effect = submit
    with caplog.at_level(logging.DEBUG):
        configure_module_logging(mode)
        asyncio.run(ValveWebNode._control_socket(fake, Socket()))
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any('_control_socket' in r.message for r in errors)
    assert fake.arm.submit.call_args.args[0]['cmd'] == 'jog_stop'
    assert 'fixture-secret-value' not in caplog.text


def test_logging_bridge_configuration_failure_keeps_node_startup_nonfatal(monkeypatch):
    import valve_detector.mode as policy
    monkeypatch.setattr(policy, '_ROS_MODE', None)
    monkeypatch.setattr(policy, 'load_mode', lambda **kwargs: Mode(mode='debug', log_level='debug'))
    logger = Mock()
    logger.get_child.side_effect = RuntimeError('fixture-secret-value')
    assert load_ros_mode(logger, strict=False) == Mode()
    logger.set_level.assert_called_with(20)


def test_every_broad_handler_has_context_logging():
    root = Path(__file__).resolve().parents[1] / 'valve_detector'
    missing = []
    for path in implementation_sources():
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.ExceptHandler):
                continue
            broad = node.type is None or isinstance(node.type, ast.Name) and node.type.id == 'Exception'
            if not broad:
                continue
            calls = [n for stmt in node.body for n in ast.walk(stmt) if isinstance(n, ast.Call)]
            # This audited helper emits first/every-50th full trace on the safety
            # channel; runtime failure-injection tests cover its logging contract.
            snapshot_delegate = path.name in ('web_arm.py', 'arm_state.py') and any(
                isinstance(n.func, ast.Name) and n.func.id == 'log_snapshot_exception'
                and [ast.unparse(a) for a in n.args] == ['self', 'exc', '_safety_logger']
                for n in calls)
            if not snapshot_delegate and not any(isinstance(n.func, ast.Attribute) and n.func.attr in ('warning', 'exception', 'error') for n in calls):
                missing.append((path.name, node.lineno))
    assert not missing
