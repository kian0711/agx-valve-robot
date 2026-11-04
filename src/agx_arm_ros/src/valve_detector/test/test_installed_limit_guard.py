"""Retain the limit guard already present in the live installed Web package."""
from source_layout import source_file, implementation_sources
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from valve_detector.chassis_web import ChassisWeb


@pytest.mark.parametrize('command',['start','goto','resume','posture','relocalize'])
def test_limit_failure_blocks_chassis_calls(command):
    chassis=ChassisWeb(factory=Mock())
    chassis.client=Mock()
    chassis.limit_guard=Mock(side_effect=ValueError('joint limit not ready'))
    with pytest.raises(ValueError,match='joint limit not ready'):chassis.command({'cmd':command})
    chassis.client.assert_not_called()
    assert not chassis.client.mock_calls


@pytest.mark.parametrize('command,method',[('stop','nav_stop_goto_waypoint'),('stop_nav','nav_stop')])
def test_limits_never_block_existing_internal_stop(command,method):
    chassis=ChassisWeb(factory=Mock());chassis.client=Mock()
    getattr(chassis.client,method).return_value={'code':0,'data':{}}
    chassis.limit_guard=Mock(side_effect=AssertionError('must allow stop'))
    assert chassis.command({'cmd':command})['ok']
    chassis.limit_guard.assert_not_called()
    getattr(chassis.client,method).assert_called_once()


def test_web_constructor_wires_installed_guard_without_constructing_nodes():
    source=source_file('web_camera_valve')
    tree=ast.parse(source.read_text())
    binding=next(n for n in ast.walk(tree) if isinstance(n,ast.Assign) and any(
        isinstance(t,ast.Attribute) and t.attr=='limit_guard' for t in n.targets))
    guard=Mock();node=SimpleNamespace(chassis=SimpleNamespace(),arm=SimpleNamespace(assert_limits_ready=guard))
    exec(compile(ast.Module(body=[binding],type_ignores=[]),'guard-binding','exec'),{'self':node})
    assert node.chassis.limit_guard is guard
