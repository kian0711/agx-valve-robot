"""Offline effector configuration: real xacro, fake bridge/SDK only."""
import ast
import logging
import math
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import xacro
import yaml
from source_layout import source_file
from agx_studio_common.site_config import load_site

ROOT = source_file('arm_bridge').parents[5]
PACKAGES = ROOT / 'src/agx_arm_ros/src'


@pytest.fixture(autouse=True)
def restore_launch_logger_factory():
    # Importing ROS launch installs LaunchLogger globally (propagate=False).
    # Model-only tests must not change how later application loggers are made.
    factory = logging.getLoggerClass()
    try:
        yield
    finally:
        logging.setLoggerClass(factory)


def methods(module, names, extra=None):
    path = source_file(module)
    tree = ast.parse(path.read_text())
    selected = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(selected) == len(names)
    scope = dict(math=math, time=time, emit=Mock(), _exception_logger=logging.getLogger(__name__))
    scope.update(extra or {})
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), scope)
    return scope


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_real_models_and_collision_references(effector):
    config = PACKAGES / 'agx_arm_moveit/config'
    mapping = {'arm_type': 'nero', 'effector_type': effector,
               'initial_positions_file': str(config / 'initial_positions.yaml')}
    urdf = ET.fromstring(xacro.process_file(str(config / 'agx_arm.urdf.xacro'), mappings=mapping).toxml())
    srdf = ET.fromstring(xacro.process_file(str(config / 'agx_arm.srdf.xacro'), mappings=mapping).toxml())
    links = {n.attrib['name'] for n in urdf.findall('link')}
    joints = {n.attrib['name'] for n in urdf.findall('joint')}
    pairs = {(n.attrib['link1'], n.attrib['link2']) for n in srdf.findall('disable_collisions')}
    assert all(a in links and b in links for a, b in pairs)
    assert {f'joint{i}' for i in range(1, 8)} <= joints
    if effector == 'none':
        assert not any('gripper' in name for name in links | joints)
        assert not any('gripper' in a+b for a, b in pairs)
        assert not srdf.findall('end_effector')
    else:
        assert {'gripper_base', 'gripper_flange'} <= links
        assert 'gripper' in joints
        assert srdf.find("group[@name='gripper']") is not None
        for link in ['gripper_base', 'gripper_flange']:
            assert (link, 'link5') not in pairs and ('link5', link) not in pairs


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_seed_uses_only_installed_joints(effector):
    f = methods('planning_boot', ['validate_positions'])['validate_positions']
    limits = {'joint1': (-1., 1.)}
    if effector == 'none':
        assert f(['joint1'], [.2], limits, effector) == {'joint1': .2}
        assert f(['joint1', 'gripper'], [.2, float('nan')], limits, effector) == {'joint1': .2}
    else:
        with pytest.raises(ValueError, match='gripper'):
            f(['joint1'], [.2], limits, effector)
        assert f(['joint1', 'gripper'], [.2, .01], limits, effector)['gripper'] == .01


@pytest.mark.parametrize('method', ['gripper_command', 'gripper_max_command'])
@pytest.mark.parametrize('dry_run', [True, False])
def test_absent_gripper_returns_rejection_without_io(method, dry_run):
    scope = methods('arm_bridge', ['_gripper_ready', method])
    obj = SimpleNamespace(effector_type='none', emit=scope['emit'])
    obj._gripper_ready = lambda **kw: scope['_gripper_ready'](obj, **kw)
    scope[method](obj, {'seq': 7, 'target_mm': 1.}, dry_run=dry_run)
    event = scope['emit'].call_args.args[0]
    assert event['state'] == 'rejected'
    assert event['message'] == '未安装末端执行器'


@pytest.mark.parametrize('method,args', [('_configured_gripper_max_mm', ()), ('_send_gripper_can', (1., .5))])
def test_absent_gripper_never_opens_bus(method, args):
    scope = methods('arm_bridge', [method])
    # No CAN/codec symbols supplied: any attempted I/O is an immediate failure.
    with pytest.raises(ValueError, match='未安装末端执行器'):
        scope[method](SimpleNamespace(effector_type='none'), *args)


def test_gripper_still_requires_fresh_feedback():
    f = methods('arm_bridge', ['_gripper_ready'])['_gripper_ready']
    with pytest.raises(ValueError, match='新鲜'):
        f(SimpleNamespace(effector_type='agx_gripper', gripper_status=None))


def test_loader_respects_explicit_site_effector():
    # The checked-in example and installed robot have different end effectors.
    path = ROOT / 'deploy/config/site.yaml'
    configured = yaml.safe_load(path.read_text())['arm']['effector_type']
    assert configured in ('none', 'agx_gripper')
    assert load_site(path).effector_type == configured


def test_repeated_stop_preserves_feedback_window():
    path = source_file('continuous_jog')
    tree = ast.parse(path.read_text())
    method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_stop')
    cls = ast.ClassDef(name='Subject', bases=[ast.Name(id='Base', ctx=ast.Load())], keywords=[], body=[method], decorator_list=[])
    class Base:
        def _stop(self, *args, **kwargs):
            self.calls += 1
    clock = SimpleNamespace(monotonic=lambda: 10.)
    scope = dict(Base=Base, time=clock)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(path), 'exec'), scope)
    obj = scope['Subject'](); obj.calls = 0
    obj._stop('first'); sample = (10.1, [0]*7, 0); obj.stop_window.append(sample)
    clock.monotonic = lambda: 10.2
    obj._stop('retry')
    assert obj.stop_check_started == 10. and obj.stop_window == [sample]
    assert obj.stop_verifying and obj.calls == 2


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_driver_effector_initialization_without_hardware(effector):
    path = PACKAGES / 'agx_arm_ctrl/agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree = ast.parse(path.read_text())
    method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '_init_effector')
    wrapper = Mock()
    scope = dict(AgxGripperWrapper=wrapper)
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), scope)
    obj = SimpleNamespace(effector_type=effector, agx_arm=object(), get_logger=Mock())
    scope['_init_effector'](obj)
    if effector == 'none':
        wrapper.assert_not_called()
        assert obj.gripper is None and obj.hand is None
    else:
        wrapper.assert_called_once_with(obj.agx_arm)
        assert obj.gripper is wrapper.return_value


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_servo_launch_defaults_follow_site(effector, monkeypatch):
    import agx_studio_common.site_config as site_config
    monkeypatch.setattr(site_config, 'load_site', lambda: SimpleNamespace(arm_type='nero', effector_type=effector))
    path = PACKAGES / 'valve_detector/launch/continuous_servo.launch.py'
    tree = ast.parse(path.read_text())
    func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'generate_launch_description')
    scope = dict(LaunchDescription=lambda a: a,
                 DeclareLaunchArgument=lambda name, **kw: (name, kw),
                 OpaqueFunction=lambda **kw: ('setup', kw), setup=Mock())
    exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), 'exec'), scope)
    args = dict(scope['generate_launch_description']())
    assert args['effector_type']['default_value'] == effector


@pytest.mark.parametrize('command', [dict(cmd='grip_adjust'), dict(cmd='capture', kind='gripper'), dict(cmd='step', index=0)])
def test_workflow_absent_gripper_rejected_before_other_work(command):
    scope = methods('valve_workflow', ['_command'])
    obj = SimpleNamespace(node=SimpleNamespace(arm=SimpleNamespace(effector_type='none')),
                          profile={'steps': [{'type': 'gripper'}]})
    with pytest.raises(ValueError, match='未安装末端执行器'):
        scope['_command'](obj, command)


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_web_visual_model_matches_site(effector):
    from ament_index_python.packages import get_package_share_directory
    path = source_file('arm_model')
    tree = ast.parse(path.read_text())
    init = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '__init__')
    block = next(n for n in init.body if isinstance(n, ast.Try) and any(
        isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'source' for t in s.targets)
        for s in n.body))
    # Execute the actual source-selection and xacro block, stop before mesh/GPU work.
    statements = block.body[:next(i for i, n in enumerate(block.body) if isinstance(n, ast.For))]
    obj = SimpleNamespace(effector_type=effector)
    scope = dict(self=obj, Path=Path, ET=ET, get_package_share_directory=get_package_share_directory)
    exec(compile(ast.Module(body=statements, type_ignores=[]), str(path), 'exec'), scope)
    links = {n.attrib['name'] for n in scope['tree'].findall('link')}
    assert ('gripper_base' in links) == (effector == 'agx_gripper')


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_ros_controller_configuration_matches_effector(effector, tmp_path):
    import tempfile
    import yaml
    path = PACKAGES / 'agx_arm_moveit/launch/demo.launch.py'
    tree = ast.parse(path.read_text())
    method = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_build_ros2_controllers_file')
    scope = dict(yaml=yaml, tempfile=SimpleNamespace(NamedTemporaryFile=lambda **kw:
        tempfile.NamedTemporaryFile(dir=tmp_path, **kw)))
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), scope)
    config = yaml.safe_load(Path(scope[method.name]('nero', effector, 'left', '')).read_text())
    assert ('/gripper_controller' in config) == (effector == 'agx_gripper')
    assert len(config['/arm_controller']['ros__parameters']['joints']) == 7


@pytest.mark.parametrize('effector', ['none', 'agx_gripper'])
def test_moveit_builder_limits_and_controller_profile(effector):
    import importlib.util
    from launch import LaunchContext
    path = PACKAGES / 'agx_arm_moveit/launch/_moveit_config_builder.py'
    spec = importlib.util.spec_from_file_location('offline_effector_builder', path)
    builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
    context = LaunchContext()
    context.launch_configurations.update(arm_type='nero', effector_type=effector,
        revo2_type='left', tcp_offset='[0,0,0,0,0,0]', initial_positions_file='')
    config = builder.build_moveit_config(context)
    limits = config.joint_limits['robot_description_planning']['joint_limits']
    assert ('gripper' in limits) == (effector == 'agx_gripper')
    assert limits['joint7']['max_velocity'] == 5.0
    controllers = config.trajectory_execution['moveit_simple_controller_manager']
    assert ('gripper_controller' in controllers['controller_names']) == (effector == 'agx_gripper')
