"""Evaluate only startup mode call expressions; never construct real ROS nodes."""
from source_layout import source_file, implementation_sources
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from valve_detector import mode

BASE = Path(__file__).resolve().parents[2]
CALLERS = [
    ('valve_detector/valve_detector/web_camera_valve.py', 'load_ros_mode'),
    ('valve_detector/valve_detector/arm_bridge.py', 'load_ros_mode'),
    ('valve_detector/valve_detector/planning_boot.py', 'load_ros_mode'),
    ('valve_detector/valve_detector/valve_detector_node.py', 'load_ros_mode'),
    ('agx_arm_ctrl/agx_arm_ctrl/mode_logging.py', 'load_ros_mode'),
]


@pytest.mark.parametrize('caller,function', CALLERS)
@pytest.mark.parametrize('limits_state', ['missing', 'excess'])
def test_non_strict_call_sites_survive_bad_speed(tmp_path, monkeypatch, caller, function, limits_state):
    path=tmp_path/'mode.yaml';path.write_text('mode: debug\ndebug: {speed_percent: 31}');path.chmod(0o600)
    limits=tmp_path/'limits.yaml'
    if limits_state=='excess':limits.write_text('speed_percent_hard_max: 30')
    original=mode.load_mode
    monkeypatch.setattr(mode,'load_mode',lambda **kw: original(path,environ={},limits_path=limits,**kw))
    monkeypatch.setattr(mode,'_ROS_MODE',None)
    tree=ast.parse((source_file(caller) if caller.startswith('valve_detector/') else BASE/caller).read_text())
    call=next(n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id==function)
    assert any(k.arg=='strict' and isinstance(k.value,ast.Constant) and k.value.value is False for k in call.keywords)
    logger=Mock();scope={'load_ros_mode':mode.load_ros_mode,'logger':logger,
                         'self':SimpleNamespace(get_logger=lambda:logger)}
    result=eval(compile(ast.Expression(body=call),'startup-call','eval'),scope)
    assert result==mode.Mode()
    logger.set_level.assert_called_once_with(20)
    assert any('mode startup failed' in call.args[0] for call in logger.error.call_args_list)


def test_strict_still_rejects_speed_after_non_strict_fallback(tmp_path, monkeypatch):
    path=tmp_path/'mode.yaml';path.write_text('mode: debug\ndebug: {speed_percent: 31}');path.chmod(0o600)
    original=mode.load_mode
    monkeypatch.setattr(mode,'_ROS_MODE',None)
    monkeypatch.setattr(mode,'load_mode',lambda **kw:original(path,environ={},limits_path=tmp_path/'missing',**kw))
    assert mode.load_ros_mode(Mock())==mode.Mode()
    with pytest.raises(mode.ModeSpeedError):mode.load_ros_mode(Mock(),strict=True)


@pytest.mark.parametrize('failure',[RuntimeError('private-data'),ImportError('private-data')])
def test_unexpected_reader_errors_are_sanitized(monkeypatch,failure):
    monkeypatch.setattr(mode,'_ROS_MODE',None)
    monkeypatch.setattr(mode,'load_mode',Mock(side_effect=failure))
    logger=Mock();assert mode.load_ros_mode(logger)==mode.Mode()
    assert 'private-data' not in str(logger.mock_calls)


def test_broken_logging_backend_does_not_abort(monkeypatch):
    monkeypatch.setattr(mode,'_ROS_MODE',None)
    monkeypatch.setattr(mode,'load_mode',Mock(side_effect=RuntimeError()))
    logger=Mock();logger.set_level.side_effect=RuntimeError();logger.error.side_effect=RuntimeError()
    assert mode.load_ros_mode(logger)==mode.Mode()
