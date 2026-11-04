"""Installed resources and metadata, without executing any helper or node."""
from pathlib import Path
import xml.etree.ElementTree as ET

from ament_index_python.packages import get_package_share_directory
import pytest

ROOT = Path(__file__).resolve().parents[5]


@pytest.mark.parametrize('package', ['hm_motor_control', 'valve_detector', 'agx_studio_common', 'valve_perception', 'agx_arm_bridge', 'agx_chassis_bridge', 'agx_task_workflow', 'agx_studio_web'])
def test_confirmed_metadata_and_changelog(package):
    share = Path(get_package_share_directory(package))
    tree = ET.parse(share / 'package.xml').getroot()
    assert tree.find('maintainer').text == 'kian'
    assert tree.find('maintainer').get('email') == 'pengyu9711@163.com'
    assert tree.findtext('license') == 'BSD-3-Clause'
    assert 'python3-pytest' in [n.text for n in tree.findall('test_depend')]
    assert (share / 'CHANGELOG.rst').is_file()


def test_hm_resources_present_and_unchanged():
    share = Path(get_package_share_directory('hm_motor_control')) / 'deploy'
    source = ROOT / 'src/agx_arm_ros/src/hm_motor_control/deploy'
    required = ['hm-motor.service', 'hm-can1.service', 'hm-can-routing.service',
                'run-motor.sh', 'can1_prepare.py', 'can2_prepare.py', 'can_routing.py']
    for name in required:
        assert (share / name).read_bytes() == (source / name).read_bytes()


def test_limits_have_one_installed_owner():
    share = Path(get_package_share_directory('agx_studio_common')) / 'config'
    for legacy in ['valve_detector', 'hm_motor_control']:
        assert not (Path(get_package_share_directory(legacy)) / 'config/limits.yaml').exists()
    for name in ['limits.yaml', 'mode.yaml.example']:
        assert (share / name).read_bytes() == (ROOT / 'deploy/config' / name).read_bytes()


def test_declared_import_dependencies():
    p = ROOT / 'src/agx_arm_ros/src/valve_detector/package.xml'
    deps = {n.text for path in p.parents[1].glob('*/package.xml') for n in ET.parse(path).getroot().findall('exec_depend')}
    assert {'python3-scipy', 'python3-websocket', 'vision_msgs'} <= deps
    assert 'pyAgxArm==1.0.0' in (ROOT / 'requirements.txt').read_text()
