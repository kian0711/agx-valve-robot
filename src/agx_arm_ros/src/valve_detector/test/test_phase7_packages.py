"""Package boundaries and legacy entry points without constructing nodes."""
from pathlib import Path
import ast
import importlib
import importlib.metadata
import json
import xml.etree.ElementTree as ET
import pytest

OWNERS = json.loads(Path(__file__).with_name('phase7-module-map.json').read_text())
ROOT = Path(__file__).resolve().parents[2]
PACKAGES = set(OWNERS.values())


@pytest.mark.parametrize('module,package', sorted(OWNERS.items()))
def test_legacy_alias_is_the_same_module(module, package):
    # Identity preserves state caches, private APIs and monkeypatch behavior.
    legacy = importlib.import_module('valve_detector.' + module)
    actual = importlib.import_module(package + '.' + module)
    assert legacy is actual


def test_package_graph_is_acyclic_and_imports_are_declared():
    graph = {}
    for package in PACKAGES:
        tree = ET.parse(ROOT / package / 'package.xml').getroot()
        dependencies = {n.text for n in tree if n.tag in ('depend', 'exec_depend')}
        graph[package] = dependencies & PACKAGES
        assert 'valve_detector' not in dependencies
        for file in (ROOT / package / package).glob('*.py'):
            for node in ast.walk(ast.parse(file.read_bytes())):
                if isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    root = node.module.split('.')[0]
                    assert root != 'valve_detector', str(file)
                    if root in PACKAGES and root != package:
                        assert root in dependencies, (file, root)
                if isinstance(node, ast.Import):
                    for item in node.names:
                        assert item.name.split('.')[0] != 'valve_detector'
    def visit(package, stack):
        assert package not in stack, stack + [package]
        for dependency in graph[package]:
            visit(dependency, stack + [package])
    for package in PACKAGES:
        visit(package, [])
    assert graph['agx_studio_common'] == set()


def test_legacy_console_entry_points_load_without_running():
    expected = {
        'valve_detector': 'valve_detector.valve_detector_node:main',
        'valve_web': 'valve_detector.web_camera_valve:main',
        'planning_boot': 'valve_detector.planning_boot:main',
        'agx-mode': 'valve_detector.mode:main',
        'agx-oneshot': 'valve_detector.oneshot_worker:main',
    }
    points = {p.name: p for p in importlib.metadata.distribution('valve_detector').entry_points
              if p.group == 'console_scripts'}
    for name, value in expected.items():
        assert points[name].value == value
        function = points[name].load()
        assert callable(function)
        module = value.split(':')[0].split('.')[-1]
        assert function.__module__ == OWNERS[module] + '.' + module


def test_hm_and_driver_use_common_mode_directly():
    for package, name in [('hm_motor_control', 'node'), ('agx_arm_ctrl', 'mode_logging')]:
        source = (ROOT / package / package / (name + '.py')).read_text()
        assert 'from agx_studio_common.mode import' in source
        assert 'from valve_detector.mode import' not in source
        tree = ET.parse(ROOT / package / 'package.xml').getroot()
        assert 'agx_studio_common' in {n.text for n in tree.findall('exec_depend')}
