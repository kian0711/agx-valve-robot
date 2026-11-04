"""Execute startup control flow with synthetic feedback, no ROS or CAN objects."""
import ast
import math
import symtable
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

from source_layout import source_file


def load_functions(path, names, scope):
    tree = ast.parse(path.read_text())
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in functions} == set(names)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), 'exec'), scope)
    return scope


@pytest.mark.parametrize('arm_type,effector_type', [
    ('nero', 'none'), ('nero', 'agx_gripper'),
    ('configured_arm', 'configured_effector'),
])
def test_main_launches_with_seed_site_after_stationary_feedback(
        tmp_path, arm_type, effector_type):
    description = tmp_path / 'agx_arm_urdf/nero/urdf'
    description.mkdir(parents=True)
    (description / 'nero_description.urdf').write_text(
        '<robot name="offline"><joint name="joint1" type="revolute">'
        '<limit lower="-1" upper="1"/></joint></robot>')
    clock = SimpleNamespace(now=0.0)
    lifecycle = []
    site = SimpleNamespace(arm_type=arm_type, effector_type=effector_type)
    node = SimpleNamespace(
        site=site, joint_at=0.0, status_at=0.0,
        joints=SimpleNamespace(name=['joint1', 'gripper'],
                               position=[0.2, 0.01], velocity=[0.0, 0.0]),
        status=SimpleNamespace(err_status=0, arm_status=0, motion_status=0,
                               communication_status_joint=[False]),
        get_logger=Mock())

    if effector_type == 'none':
        node.joints = SimpleNamespace(name=['joint1'], position=[0.2], velocity=[0.0])

    def monotonic():
        clock.now += 1.0
        return clock.now

    def spin_once(current, timeout_sec):
        assert current is node
        current.joint_at = current.status_at = clock.now + 1.0

    def destroy():
        lifecycle.append('destroy')
        node.site = None  # Launch must use the already captured configuration.

    def shutdown():
        lifecycle.append('shutdown')

    node.destroy_node = destroy
    launch = Mock()
    status = Mock()
    scope = dict(
        rclpy=SimpleNamespace(init=Mock(), ok=lambda: True,
                              spin_once=spin_once, shutdown=shutdown),
        Seed=lambda: node, Path=Path,
        get_package_share_directory=lambda name: str(tmp_path),
        ET=ET, time=SimpleNamespace(monotonic=monotonic), math=math,
        SEED_TIMEOUT_SECONDS=15.0, STABLE_SECONDS=2.0,
        publish_status=status, yaml=yaml,
        tempfile=SimpleNamespace(NamedTemporaryFile=lambda **kw:
            tempfile.NamedTemporaryFile(dir=tmp_path, **kw)),
        os=SimpleNamespace(execvp=launch))
    load_functions(source_file('planning_boot'), ['validate_positions', 'main'], scope)
    scope['main'](['--offline-test'])
    scope['rclpy'].init.assert_called_once_with(args=['--offline-test'])
    executable, argv = launch.call_args.args
    assert executable == 'ros2'
    assert argv[:4] == ['ros2', 'launch', 'agx_arm_moveit', 'demo.launch.py']
    assert f'arm_type:={arm_type}' in argv
    assert f'effector_type:={effector_type}' in argv
    assert {'follow:=true', 'auto_control_gate:=true', 'use_rviz:=false'} <= set(argv)
    seed_file = Path(next(arg.split(':=', 1)[1] for arg in argv
                          if arg.startswith('initial_positions_file:=')))
    assert seed_file.parent == tmp_path
    assert yaml.safe_load(seed_file.read_text()) == {
        'initial_positions': ({'joint1': 0.2} if effector_type == 'none'
                              else {'joint1': 0.2, 'gripper': 0.01})}
    assert lifecycle == ['destroy', 'shutdown']
    assert status.call_args.args[0] == 'launching'
    launch.assert_called_once()


def test_gripper_query_binds_configured_port_without_real_can():
    path = source_file('arm_bridge')
    tree = ast.parse(path.read_text())
    bridge = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                  and any(isinstance(f, ast.FunctionDef) and
                          f.name == '_configured_gripper_max_mm' for f in n.body))
    method = next(f for f in bridge.body if isinstance(f, ast.FunctionDef)
                  and f.name == '_configured_gripper_max_mm')
    assert method.args.args[0].arg == 'self'
    assert not method.decorator_list
    bus = Mock()
    bus.recv.return_value = SimpleNamespace(data=b'\x00\x46')
    fake_can = SimpleNamespace(Bus=Mock(return_value=bus), Message=Mock())
    codec = Mock()
    codec.encode_477_param_enquiry_and_config.return_value = b'query'
    scope = dict(can=fake_can, Codec=lambda: codec,
                 ArmMsgParamEnquiryAndConfig=Mock(), time=SimpleNamespace(sleep=Mock()))
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), scope)
    assert scope['_configured_gripper_max_mm'](
        SimpleNamespace(arm_can_port='configured-mock-port', effector_type='agx_gripper')) == 70.0
    assert fake_can.Bus.call_args.kwargs['channel'] == 'configured-mock-port'
    bus.send.assert_called_once()
    bus.shutdown.assert_called_once()


def test_bridge_entrypoint_scopes_do_not_reference_unbound_self():
    root = source_file('planning_boot').parent
    findings = []

    def inspect(table, path):
        for child in table.get_children():
            symbols = {s.get_name(): s for s in child.get_symbols()}
            symbol = symbols.get('self')
            if child.get_type() == 'function' and symbol is not None:
                if symbol.is_referenced() and symbol.is_global():
                    findings.append((path.name, child.get_name(), child.get_lineno()))
            inspect(child, path)

    for path in sorted(root.glob('*.py')):
        inspect(symtable.symtable(path.read_text(), str(path), 'exec'), path)
    assert not findings, findings
