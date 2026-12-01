"""Site/default-path/calibration checks use temporary data and mocked transports."""
from source_layout import source_file, implementation_sources
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import ast
import pytest

from valve_detector import paths
from valve_detector.site_config import load_site
from valve_detector.handeye_config import handeye_arguments


@pytest.fixture
def clean_paths(monkeypatch):
    monkeypatch.setenv('HOME', '/home/dog')
    for key in ['AGX_WS', 'AGX_LOG_DIR', 'AGX_STUDIO_CONFIG_DIR']:
        monkeypatch.delenv(key, raising=False)


def test_paths_use_consolidated_workspace_defaults(clean_paths):
    assert paths.config_file('mode.yaml') == Path('/home/dog/.config/agx-studio/mode.yaml')
    assert paths.workspace_path('records/dog_ops_recovery.log') == Path('/home/dog/agx_arm/records/dog_ops_recovery.log')
    assert paths.record_log('audit.log') == Path('/home/dog/agx_arm/records/audit.log')
    assert paths.log_path('valve_web_camera.pid') == Path('/home/dog/logs/valve_web_camera.pid')
    assert paths.autostart_path('initial_position.json') == Path('/home/dog/nero_autostart/initial_position.json')


def test_path_overrides(clean_paths, monkeypatch, tmp_path):
    for key, sub in [('AGX_WS', 'ws with spaces'), ('AGX_LOG_DIR', 'logs'), ('AGX_STUDIO_CONFIG_DIR', 'private')]:
        monkeypatch.setenv(key, str(tmp_path / sub))
    assert paths.workspace_path('data/web_photos') == tmp_path / 'ws with spaces/data/web_photos'
    assert paths.config_file('web-token') == tmp_path / 'private/web-token'
    assert paths.record_log('audit.log') == tmp_path / 'logs/audit.log'
    monkeypatch.setenv('AGX_WS', 'relative')
    with pytest.raises(ValueError):
        paths.workspace()


def test_site_defaults_same_in_both_modes(monkeypatch):
    monkeypatch.setenv('AGX_MODE', 'production')
    production = load_site()
    monkeypatch.setenv('AGX_MODE', 'debug')
    assert load_site() == production
    assert production.chassis_host == '.'.join(['192', '168', '123', '100'])
    assert production.chassis_port == 8888
    assert production.camera_serial == 'CC1N' + '16203VW'
    assert production.camera_product == '0x0657'
    assert (production.arm_can_port, production.hm_channel) == ('can0', 'can2')
    assert (production.arm_type, production.effector_type, production.fw_version) == ('nero', 'none', 'v120')


def test_static_tf_digits_unchanged():
    assert handeye_arguments() == [
        '--x', '0.085777106613599', '--y', '-0.033877382900866', '--z', '0.044399312533073',
        '--qx', '0.558857738263149', '--qy', '-0.006002354978639', '--qz', '0.829241671766736',
        '--qw', '0.000499923611251', '--frame-id', 'gripper_flange', '--child-frame-id', 'camera_link']


def test_arm_transport_uses_parameter_without_real_bus(monkeypatch):
    from valve_detector.arm_bridge import Bridge
    import valve_detector.arm_bridge as module
    bus = Mock()
    factory = Mock(return_value=bus)
    monkeypatch.setattr(module.can, 'Bus', factory)
    arm = NS(effector_type='agx_gripper', arm_can_port='can7', _gripper_frame=Mock(return_value=object()))
    Bridge._send_gripper_can(arm, 1, 1)
    assert factory.call_args.kwargs['channel'] == 'can7'
    bus.send.assert_called_once()
    bus.shutdown.assert_called_once()


def test_no_runtime_absolute_dog_paths_or_site_identifiers():
    root = Path(__file__).resolve().parents[1] / 'valve_detector'
    for file in implementation_sources():
        text = file.read_text()
        assert '/home/' + 'dog' not in text
        assert '.'.join(['192', '168', '123', '100']) not in text
        assert 'CC1N' + '16203VW' not in text
